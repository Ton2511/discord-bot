import discord
from discord.ext import commands
from datetime import datetime, timedelta
import json
import asyncio

TOKEN = "MTQyNTQ1ODk2MDEwNTk5NjMxOQ.GrWOQ0.wUGrQPJl4JSux0hQOaE0Oz9POmamfU_sVu4yOU"
PREFIX = "!"
intents = discord.Intents.all()
bot = commands.Bot(command_prefix=PREFIX, intents=intents)

# ชื่อช่องแจ้งเตือน
NOTIFY_CHANNEL_NAME = "แจ้งเตือนสถานะ-member"

# ไฟล์เก็บข้อมูลสมาชิกที่ได้ยศ
DATA_FILE = "member_roles.json"


# โหลดข้อมูลจากไฟล์ JSON
def load_data():
    try:
        with open(DATA_FILE, "r") as f:
            return json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        return {}


# บันทึกข้อมูลลงไฟล์ JSON
def save_data(data):
    with open(DATA_FILE, "w") as f:
        json.dump(data, f, indent=4, ensure_ascii=False)


@bot.event
async def on_ready():
    print(f"✅ Logged in as {bot.user}")

    data = load_data()
    to_remove = []

    for user_id, info in data.items():
        expires_at = datetime.fromisoformat(info["expires_at"])
        remaining = (expires_at - datetime.now()).total_seconds()
        if remaining > 0:
            bot.loop.create_task(remove_role_later(int(user_id), expires_at))
        else:
            to_remove.append(user_id)

    # ลบข้อมูลที่หมดอายุไปแล้ว
    for user_id in to_remove:
        data.pop(user_id, None)
    save_data(data)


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

    # วันที่หมดอายุ
    expires_at = datetime.now() + timedelta(days=30 * months)
    data = load_data()
    data[str(member.id)] = {"role_id": role.id, "expires_at": expires_at.isoformat()}
    save_data(data)

    # หาช่องแจ้งเตือน
    notify_channel = discord.utils.get(guild.text_channels, name=NOTIFY_CHANNEL_NAME)

    msg = (
        f"✅ {member.mention} ได้รับยศ **{role_name}** "
        f"เป็นเวลา **{months} เดือน** (หมดอายุ: {expires_at.strftime('%d/%m/%Y %H:%M')})"
    )

    await ctx.send(msg)
    if notify_channel:
        await notify_channel.send(msg)

    bot.loop.create_task(remove_role_later(member.id, expires_at))


async def remove_user_from_forum_threads(guild, member):
    """เตะสมาชิกออกจากทุกกระทู้ในฟอรัมที่ชื่อแจ้งเตือน"""
    forum_channel = discord.utils.get(guild.channels, name=NOTIFY_CHANNEL_NAME)

    if forum_channel and isinstance(forum_channel, discord.ForumChannel):
        for thread in forum_channel.threads:
            if member in thread.members:
                try:
                    await thread.remove_user(member)
                    print(f"Removed {member} from thread {thread.name}")
                except Exception as e:
                    print(f"⚠️ Error removing {member} from {thread.name}: {e}")


async def remove_role_later(member_id, expires_at):
    """รอจนถึงวันหมดอายุแล้วลบ role และเตะออกจาก forum"""
    await asyncio.sleep(max(0, (expires_at - datetime.now()).total_seconds()))

    data = load_data()
    if str(member_id) not in data:
        return

    for guild in bot.guilds:
        member = guild.get_member(member_id)
        if not member:
            continue

        role_id = data[str(member_id)]["role_id"]
        role = guild.get_role(role_id)

        if role and role in member.roles:
            await member.remove_roles(role)

            # ลบสิทธิ์จาก forum threads
            await remove_user_from_forum_threads(guild, member)

            # แจ้งเตือน
            notify_channel = discord.utils.get(guild.text_channels, name=NOTIFY_CHANNEL_NAME)
            if notify_channel:
                await notify_channel.send(f"❌ ยศ **Member** ของ {member.mention} หมดอายุแล้ว และถูกถอดออกจาก forum แล้ว")

    # ลบข้อมูลจากไฟล์
    data.pop(str(member_id), None)
    save_data(data)


@bot.command()
async def ping(ctx):
    await ctx.send("Pong!")

@bot.command()
@commands.has_permissions(manage_roles=True)
async def removemember(ctx, member: discord.Member):
    """ลบยศ Member ออกจากสมาชิกและลบข้อมูลออกจากไฟล์"""
    guild = ctx.guild
    role_name = "Member"
    role = discord.utils.get(guild.roles, name=role_name)
    data = load_data()

    # ตรวจว่ามีข้อมูลในไฟล์ไหม
    if str(member.id) in data:
        data.pop(str(member.id), None)
        save_data(data)

    # ถ้ามียศอยู่จริงใน Discord ให้ถอดออก
    if role and role in member.roles:
        await member.remove_roles(role)
        await ctx.send(f"❌ ได้ลบยศ **{role_name}** ของ {member.mention} เรียบร้อยแล้ว")
    else:
        await ctx.send(f"⚠️ {member.mention} ไม่มีบทบาท **{role_name}** อยู่แล้ว")

    # แจ้งเตือนในช่องแจ้งเตือน (ถ้ามี)
    notify_channel = discord.utils.get(guild.text_channels, name=NOTIFY_CHANNEL_NAME)
    if notify_channel:
        await notify_channel.send(f"🧹 ยศ **{role_name}** ของ {member.mention} ถูกลบโดย {ctx.author.mention}")



bot.run(TOKEN)
