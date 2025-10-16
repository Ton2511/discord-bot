import discord
from discord.ext import commands
from datetime import datetime, timedelta
import asyncio
import os
from pymongo import MongoClient

# ดึง TOKEN และ MongoDB URI จาก Environment
TOKEN = os.getenv("TOKEN")
MONGO_URI = os.getenv("MONGO_URI")

PREFIX = "!"
intents = discord.Intents.all()
bot = commands.Bot(command_prefix=PREFIX, intents=intents)

# เชื่อม MongoDB Atlas
client = MongoClient(
    MONGO_URI,
    tls=True,  # บังคับ SSL/TLS
    tlsAllowInvalidCertificates=True  # ชั่วคราวสำหรับ test บน Render
)

db = client["discord_bot"]
members_collection = db["members"]

# ชื่อช่องแจ้งเตือน
NOTIFY_CHANNEL_NAME = "แจ้งเตือนสถานะ-member"

@bot.event
async def on_ready():
    print(f"✅ Logged in as {bot.user}")

    # ตรวจสอบสมาชิกที่มี role หมดอายุแล้ว
    for record in members_collection.find():
        member_id = int(record["member_id"])
        expires_at = record["expires_at"]
        if expires_at > datetime.utcnow():
            bot.loop.create_task(remove_role_later(member_id, expires_at))
        else:
            # หมดอายุแล้ว ให้ลบออก
            await remove_role(member_id)


@bot.command()
@commands.has_permissions(manage_roles=True)
async def member(ctx, member: discord.Member, months: int = 1):
    """ให้ยศ Member ตามจำนวนเดือนที่กำหนด (ค่าเริ่มต้น = 1 เดือน)"""
    guild = ctx.guild
    role_name = "Member"

    # หา role ถ้าไม่มีให้สร้างใหม่
    role = discord.utils.get(guild.roles, name=role_name)
    if not role:
        role = await guild.create_role(name=role_name, colour=discord.Colour.green())
        await ctx.send(f"🔧 สร้างยศ {role_name} ใหม่เรียบร้อย")

    # ให้ role กับสมาชิก
    await member.add_roles(role)

    # กำหนดวันหมดอายุ
    expires_at = datetime.utcnow() + timedelta(days=30 * months)

    # บันทึกใน MongoDB
    members_collection.update_one(
        {"member_id": str(member.id)},
        {"$set": {"role_id": role.id, "expires_at": expires_at}},
        upsert=True
    )

    # แจ้งเตือน
    notify_channel = discord.utils.get(guild.text_channels, name=NOTIFY_CHANNEL_NAME)
    msg = (
        f"✅ {member.mention} ได้รับยศ **{role_name}** "
        f"เป็นเวลา **{months} เดือน** (หมดอายุ: {expires_at.strftime('%d/%m/%Y %H:%M')} UTC)"
    )
    await ctx.send(msg)
    if notify_channel:
        await notify_channel.send(msg)

    # ตั้งเวลาลบ role
    bot.loop.create_task(remove_role_later(member.id, expires_at))


async def remove_role(member_id):
    """ลบ role Member และข้อมูล MongoDB"""
    for guild in bot.guilds:
        member = guild.get_member(member_id)
        if not member:
            continue
        role = discord.utils.get(guild.roles, name="Member")
        if role and role in member.roles:
            await member.remove_roles(role)
        # ลบจาก MongoDB
        members_collection.delete_one({"member_id": str(member_id)})

        # แจ้งเตือน
        notify_channel = discord.utils.get(guild.text_channels, name=NOTIFY_CHANNEL_NAME)
        if notify_channel:
            await notify_channel.send(f"❌ ยศ **Member** ของ {member.mention} หมดอายุแล้ว")


async def remove_role_later(member_id, expires_at):
    """รอจนถึงวันหมดอายุแล้วลบ role"""
    await asyncio.sleep(max(0, (expires_at - datetime.utcnow()).total_seconds()))
    await remove_role(member_id)


@bot.command()
@commands.has_permissions(manage_roles=True)
async def removemember(ctx, member: discord.Member):
    """ลบยศ Member ออกจากสมาชิกและลบข้อมูล MongoDB"""
    role = discord.utils.get(ctx.guild.roles, name="Member")
    if role and role in member.roles:
        await member.remove_roles(role)
    members_collection.delete_one({"member_id": str(member.id)})

    # แจ้งเตือน
    notify_channel = discord.utils.get(ctx.guild.text_channels, name=NOTIFY_CHANNEL_NAME)
    await ctx.send(f"🧹 ยศ **Member** ของ {member.mention} ถูกลบเรียบร้อยแล้ว")
    if notify_channel:
        await notify_channel.send(f"🧹 ยศ **Member** ของ {member.mention} ถูกลบโดย {ctx.author.mention}")


@bot.command()
async def ping(ctx):
    await ctx.send("Pong!")


bot.run(TOKEN)
