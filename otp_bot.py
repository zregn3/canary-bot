import discord
from discord import app_commands
import asyncio
import time
import imaplib
import email
import re
import html
from email.utils import parsedate_to_datetime
import sqlite3
import os
from dotenv import load_dotenv
import secrets

load_dotenv()

# === CONFIG ===
IMAP_EMAIL = os.getenv('IMAP_EMAIL')  # zregn56@gmail.com
IMAP_PASSWORD = os.getenv('IMAP_PASSWORD')  # yclr ryey aeja twja
IMAP_SERVER = "imap.gmail.com"
IMAP_PORT = 993
PAID_ROLE_ID = 1234567890123456789  # Replace with your role ID
PROMO_PRICE = 990  # cents ($9.90)

intents = discord.Intents.default()
intents.message_content = True
client = discord.Client(intents=intents)
tree = app_commands.CommandTree(client)

# Database
conn = sqlite3.connect('promos.db')
c = conn.cursor()
c.execute('''CREATE TABLE IF NOT EXISTS promos 
             (user_id TEXT PRIMARY KEY, code TEXT UNIQUE, owed INTEGER DEFAULT ?, paid INTEGER DEFAULT 0, confirmed INTEGER DEFAULT 0)''', (PROMO_PRICE,))
conn.commit()

# === OTP FUNCTIONS (from your file) ===
def fetch_otp(to_email, min_age_seconds=30, max_wait_time=60):
    print(f"checking {to_email}")
    try:
        mail = imaplib.IMAP4_SSL(IMAP_SERVER, IMAP_PORT)
        mail.login(IMAP_EMAIL, IMAP_PASSWORD)
        mail.select("inbox")
        start_time = time.time()
        cutoff_time = time.time() - min_age_seconds
        
        while time.time() - start_time < max_wait_time:
            try:
                mail.select("inbox")
                status, messages = mail.search(None, f'(TO "{to_email}" SUBJECT "verification code")')
                if status == "OK" and messages[0]:
                    email_ids = messages[0].split()
                    if email_ids:
                        for email_id in reversed(email_ids[-10:]):
                            status, msg_data = mail.fetch(email_id, "(RFC822)")
                            if status == "OK":
                                email_message = email.message_from_bytes(msg_data[0][1])
                                email_date = email_message["Date"]
                                if email_date:
                                    try:
                                        email_timestamp = parsedate_to_datetime(email_date).timestamp()
                                        if email_timestamp >= cutoff_time:
                                            age_seconds = int(time.time() - email_timestamp)
                                            print(f"found email ({age_seconds}s old)")
                                            body_text = ""
                                            if email_message.is_multipart():
                                                for part in email_message.walk():
                                                    if part.get_content_type() == "text/html":
                                                        body = part.get_payload(decode=True)
                                                        if body:
                                                            body_text = body.decode('utf-8', errors='ignore')
                                                            break
                                            else:
                                                body = email_message.get_payload(decode=True)
                                                if body:
                                                    body_text = body.decode('utf-8', errors='ignore')
                                            body_text = re.sub(r'<[^>]+>', ' ', body_text)
                                            body_text = html.unescape(body_text)
                                            code_match = re.search(r'(?:Your verification code is:?\s*)[:\s]*(\d{6})', body_text, re.IGNORECASE)
                                            if not code_match:
                                                code_match = re.search(r'\b(\d{6})\b', body_text)
                                            if code_match:
                                                code = code_match.group(1)
                                                if code not in ["000000", "123456", "111111", "222222", "333333", "444444", "555555", "666666", "777777", "888888", "999999"]:
                                                    print(f"found code: {code}")
                                                    mail.close()
                                                    mail.logout()
                                                    return code
                                            print("no code found, continuing...")
                                    except Exception as e:
                                        print(f"error: {e}")
                                        continue
                elapsed = int(time.time() - start_time)
                remaining = max_wait_time - elapsed
                if remaining > 0:
                    print(f"scanning... ({elapsed}s/{max_wait_time}s)")
                    time.sleep(2)
            except Exception as e:
                print(f"error: {e}")
                time.sleep(2)
        mail.close()
        mail.logout()
        print("timeout")
        return None
    except Exception as e:
        print(f"error: {e}")
        return None

# === COMMANDS ===
@tree.command(name="otp", description="Fetch latest OTP from email")
@app_commands.describe(email="Email address OTP was sent to")
async def otp_command(interaction: discord.Interaction, email: str):
    if not email or "@" not in email:
        await interaction.response.send_message("❌ Invalid email", ephemeral=True)
        return
    
    embed = discord.Embed(title="🔍 Checking for OTP", description=f"Checking `{email}`\nLooking for emails <30s old", color=0x808080)
    await interaction.response.send_message(embed=embed)
    status_message = await interaction.original_response()
    
    try:
        loop = asyncio.get_event_loop()
        otp_code = await loop.run_in_executor(None, fetch_otp, email, 30, 60)
        if otp_code:
            success_embed = discord.Embed(title="✅ OTP Found", description=f"``````", color=0x00FF00)
            success_embed.add_field(name="Email", value=email, inline=False)
            await status_message.edit(embed=success_embed)
        else:
            error_embed = discord.Embed(title="❌ No OTP Found", description=f"Checked `{email}`\nNo recent verification emails found", color=0xFF0000)
            await status_message.edit(embed=error_embed)
    except Exception as e:
        error_embed = discord.Embed(title="❌ Error", description=f"``````", color=0xFF0000)
        await status_message.edit(embed=error_embed)

@tree.command(name="getpromo", description="Get your unique promo code")
async def get_promo(interaction: discord.Interaction):
    user_id = str(interaction.user.id)
    c.execute("SELECT * FROM promos WHERE user_id=?", (user_id,))
    result = c.fetchone()
    
    if result and result[4] == 1:  # Confirmed
        await interaction.response.send_message(f"✅ **{interaction.user.mention}** - Promo: `{result[1]}`\n💰 **PAID & CONFIRMED**")
        return
    
    if not result:
        code = secrets.token_hex(8).upper()
        c.execute("INSERT INTO promos (user_id, code, owed) VALUES (?, ?, ?)", (user_id, code, PROMO_PRICE))
        conn.commit()
        owed = PROMO_PRICE
    else:
        owed = result[2]
    
    status = "✅ CONFIRMED" if result and result[4] else f"⏳ Owes ${owed/100:.2f}"
    await interaction.response.send_message(f"**Your promo:** `{result[1] if result else code}`\n💰 **{status}**")

@tree.command(name="paid", description="Report payment made (awaiting staff confirmation)")
async def paid(interaction: discord.Interaction):
    user_id = str(interaction.user.id)
    c.execute("UPDATE promos SET paid=1 WHERE user_id=?", (user_id,))
    conn.commit()
    await interaction.response.send_message("💳 **Payment reported!** Awaiting staff confirmation...")

@tree.command(name="confirmpayment", description="Confirm payment (ADMIN ONLY)")
@app_commands.describe(user="User to confirm payment for")
async def confirm_payment(interaction: discord.Interaction, user: discord.User):
    if not interaction.user.guild_permissions.administrator:
        await interaction.response.send_message("❌ Admin only!", ephemeral=True)
        return
    
    db_id = str(user.id)
    c.execute("UPDATE promos SET confirmed=1 WHERE user_id=?", (db_id,))
    conn.commit()
    
    role = interaction.guild.get_role(PAID_ROLE_ID)
    if role:
        await user.add_roles(role)
    
    await interaction.response.send_message(f"✅ **Payment confirmed for {user.mention}!**\nRole granted!")

@client.event
async def on_ready():
    print(f'{client.user} online - Promo + OTP Bot')
    await tree.sync()
    print('Commands synced!')

if __name__ == "__main__":
    client.run(os.getenv('DISCORD_TOKEN'))
