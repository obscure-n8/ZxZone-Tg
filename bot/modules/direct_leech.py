import os
import re
import time
import uuid
import shutil
import asyncio
from dataclasses import replace
from wzgram import filters
from bot import LOGGER
from bot.core.config_manager import ZxConfig
from bot.core.db_manager import DbManager
from bot.core.zx_client import ZxClient
from bot.helper.security.security import is_authorized, check_storage_and_limit
from bot.helper.status import status_manager
from bot.helper.uploaders.upload_utils import send_task_completed, send_task_failed, safe_name
from bot.helper.tasks.task_args import LeechArgs, parse_leech_args
from bot.helper.tasks.task_progress import TaskProgress
from bot.helper.files.file_naming import (
    apply_user_affixes, rename_path, rename_with_ext, sanitize_filename, split_ext,
)
from bot.helper.files.archive_utils import create_archive, extract_archive, is_archive, list_files
from bot.helper.downloaders.tg_downloader import download_telegram_media, get_media, media_filename
from bot.helper.downloaders.http_downloader import name_from_url
from bot.helper.downloaders.link_downloader import download_link
from bot.helper.files.file_types import ensure_extension
from bot.helper.files.split_limits import split_size
from bot.helper.uploaders.leech_uploader import (
    delivery_keyboard, get_uploader, upload_files,
)
from bot.helper.common.utils import format_size
import html
from bot.helper.uploaders.gdrive_uploader import upload_to_gdrive
from bot.helper.uploaders.clink_uploader import upload_files_to_hosts
from bot.helper.files.user_files import user_token_path, GLOBAL_TOKEN, ROOT_TOKEN, GLOBAL_ACCOUNTS_DIR
from wzgram.types import InlineKeyboardMarkup, InlineKeyboardButton
import random

# Later volumes of a split archive: 7z opens them through the first one.
_LATER_PART = re.compile(r"(\.part0*([2-9]|[1-9]\d+)\.rar|\.[rz]\d\d|\.(7z|zip)\.(?!001)\d{3})$", re.I)
_VOLUME = re.compile(r"(\.part\d+\.rar|\.[rz]\d\d|\.(7z|zip)\.\d{3})$", re.I)
_RUNNERS = set()  # strong references so running tasks are not garbage collected
PENDING_SELECTION = {}


def _size_guard(limit_gb: float):
    """Checker that enforces a GB limit and keeps MIN_FREE_DISK_GB free afterwards."""
    def check(size: int):
        ok, reason = check_storage_and_limit(size, limit_gb)
        if not ok:
            raise RuntimeError(reason)
        if size > shutil.disk_usage(".").free - ZxConfig.MIN_FREE_DISK_GB * (1024 ** 3):
            raise RuntimeError("Not enough free disk space for this task.")
    return check


def _notice(body: str) -> str:
    return (
        "◈ <b>𝗭𝘅𝗭𝗼𝗻𝗲 𝗦𝘆𝘀𝘁𝗲𝗺 𝗡𝗼𝘁𝗶𝗰𝗲</b>\n"
        "────────────────────────\n" + body
    )


def _mirror_configured(uid: int, user_data: dict) -> bool:
    if user_data.get("gdrive_id") or ZxConfig.GDRIVE_ID or ZxConfig.CLOUD_FOLDER_ID:
        if (
            os.path.isfile(user_token_path(uid))
            or os.path.isfile(GLOBAL_TOKEN)
            or os.path.isfile(ROOT_TOKEN)
            or (os.path.isdir(GLOBAL_ACCOUNTS_DIR) and any(
                name.lower().endswith(".json")
                for name in os.listdir(GLOBAL_ACCOUNTS_DIR)
            ))
        ):
            return True
    return (
        os.path.isfile(user_token_path(uid))
        or os.path.isfile(GLOBAL_TOKEN)
        or os.path.isfile(ROOT_TOKEN)
        or (os.path.isdir(GLOBAL_ACCOUNTS_DIR) and any(
            name.lower().endswith(".json")
            for name in os.listdir(GLOBAL_ACCOUNTS_DIR)
        ))
    )


def _usage(suffix: str) -> str:
    cmd = f"/leech{suffix}"
    return _notice(
        "┌ Status : Invalid Request\n"
        f"├ Link   : <code>{cmd} https://link.com</code>\n"
        f"├ Media  : reply to a file with <code>{cmd}</code>, or use it as the caption\n"
        "├ Rename : <code>-n NewName</code>\n"
        "├ Zip    : <code>-z</code> or <code>-z password</code>\n"
        "└ Unzip  : <code>-e</code> or <code>-e password</code>"
    )


def _find_source(message, args: LeechArgs):
    """Priority: link in the command, own media, replied media, link in replied text."""
    if args.link:
        return args.link, None
    reply = message.reply_to_message
    for candidate in (message, reply):
        if get_media(candidate)[0]:
            return "", candidate
    if reply:
        found = re.search(r"https?://\S+", reply.text or reply.caption or "")
        if found:
            return found.group(0).rstrip(")]>.,"), None
    return "", None


async def _extract_all(path: str, out_dir: str, password: str, on_percent, check):
    """Extract one archive, or every archive inside a downloaded folder."""
    if os.path.isfile(path):
        if not is_archive(path):
            raise RuntimeError("-e needs an archive (zip, rar, 7z, tar, ...).")
        return await extract_archive(path, out_dir, password, check, on_percent)

    everything = list_files(path)
    archives = [p for p in everything if is_archive(p) and not _LATER_PART.search(p)]
    if not archives:
        raise RuntimeError("-e found no archive in this folder.")
    for archive in archives:
        relative = os.path.relpath(os.path.dirname(archive), path)
        target = out_dir if len(archives) == 1 else os.path.join(
            out_dir, relative, split_ext(os.path.basename(archive))[0])
        used = sum(os.path.getsize(p) for p in list_files(out_dir))
        await extract_archive(archive, os.path.normpath(target), password,
                              lambda size: check(size + used), on_percent)
    # keep the folder's other files (subtitles, notes, ...)
    for item in everything:
        if item not in archives and not _VOLUME.search(item):
            destination = os.path.join(out_dir, os.path.relpath(item, path))
            os.makedirs(os.path.dirname(destination), exist_ok=True)
            if not os.path.exists(destination):
                os.replace(item, destination)


async def _process_and_upload(message, args, url, media_msg, task, reporter, root) -> tuple[str, int]:
    """Download -> extract -> rename -> compress -> split/upload."""
    uid = message.from_user.id if message.from_user else 0
    user_data = DbManager.get_user_data(uid)
    if getattr(args, "select", False):
        user_data = dict(user_data)
        user_data["upload_as_media"] = True
    dl_dir = os.path.join(root, "download")
    out_dir = os.path.join(root, "extracted")
    pack_dir = os.path.join(root, "archive")
    work_dir = os.path.join(root, "work")  # thumbnails; never uploaded as content
    os.makedirs(dl_dir, exist_ok=True)

    work = {"extract": 0, "zip": 0}  # byte totals, so the card can show Done and ETA

    async def extracting(percent):
        await reporter.update("Extracting", percent, work["extract"], percent_only=True)

    async def archiving(percent):
        await reporter.update("Zipping", percent, work["zip"], percent_only=True)

    extract_guard = _size_guard(ZxConfig.EXTRACT_LIMIT)

    def track_extract(size):
        work["extract"] = size
        extract_guard(size)

    # 1. Download (a folder link gives a folder path)
    kind = None
    if media_msg:
        check_download = _size_guard(ZxConfig.DIRECT_LIMIT)
        kind, media = get_media(media_msg)
        check_download(getattr(media, "file_size", 0) or 0)
        task["file_name"] = media_filename(kind, media)
        path = await download_telegram_media(
            media_msg, os.path.abspath(os.path.join(dl_dir, task["file_name"])), reporter
        )
        check_download(0)
    else:
        path = await download_link(
            url, dl_dir, uid=uid, user_data=user_data, reporter=reporter,
            size_guard=_size_guard, headers=getattr(args, "headers", None),
        )

    # Give extension-less files their real type before -e / -n look at the names
    if os.path.isfile(path):
        path = ensure_extension(path)
    else:
        for item in list_files(path):
            ensure_extension(item)
    name = os.path.basename(path)
    task["file_name"] = name

    # 2. Extract
    if args.extract:
        await reporter.update("Extracting", 0, 0, percent_only=True)
        await _extract_all(path, out_dir, args.unzip_password, extracting, track_extract)
        shutil.rmtree(dl_dir, ignore_errors=True)
        files = list_files(out_dir)
        if not files:
            raise RuntimeError("The archive contains no files.")
        content = files[0] if len(files) == 1 else out_dir
        display = os.path.basename(files[0]) if len(files) == 1 else split_ext(name)[0]
        kind = None
    elif os.path.isdir(path):
        files = list_files(path)
        if not files:
            raise RuntimeError("The folder contains no files.")
        content = files[0] if len(files) == 1 else path
        display = os.path.basename(content)
    else:
        content, display, files = path, name, [path]

    # 3. Rename. "-z -n Name.zip" names only the archive, not the file inside.
    archive_name_given = args.compress and args.new_name.lower().endswith((".zip", ".7z"))
    if args.new_name and not archive_name_given:
        if os.path.isfile(content):
            content = rename_path(content, rename_with_ext(args.new_name, os.path.basename(content)))
            files = [content]
            display = os.path.basename(content)
        else:
            display = sanitize_filename(args.new_name, display)

    # 4. Compress, or apply the user's prefix/suffix to each file
    if args.compress:
        if archive_name_given:
            archive_name = sanitize_filename(args.new_name)
        else:
            stem = split_ext(display)[0] if os.path.isfile(content) else display
            archive_name = f"{stem}.zip"
        archive_name = apply_user_affixes(archive_name, user_data)
        size = sum(os.path.getsize(p) for p in files)
        _size_guard(ZxConfig.ARCHIVE_LIMIT)(size)
        limit = split_size(user_data, None, get_uploader())
        task["file_name"] = display = archive_name
        work["zip"] = size
        await reporter.update("Zipping", 0, size, percent_only=True)
        files = await create_archive(
            content, os.path.join(pack_dir, archive_name), args.zip_password,
            volume_size=limit if size > limit - 16 * 1024 * 1024 else 0,  # leave room for headers
            on_percent=archiving,
        )
        for folder in (dl_dir, out_dir):
            shutil.rmtree(folder, ignore_errors=True)
        kind = None
    else:
        files = [
            rename_path(p, apply_user_affixes(os.path.basename(p), user_data)) for p in files
        ]
        if len(files) == 1:
            display = os.path.basename(files[0])

    # 5. Upload
    if getattr(args, "mirror", False):
        reporter.task.update(destination="gdrive", mode="#GDrive", stage="Uploading to GDrive")
        uploaded_items, parent_id = await upload_to_gdrive(
            files,
            uid=uid,
            user_data=user_data,
            reporter=reporter,
            destination_name=display,
        )
        uploaded = sum(os.path.getsize(p) for p in files if os.path.isfile(p))
        links = [item.get("webViewLink") for item in uploaded_items if item.get("webViewLink")]
        index_base = ZxConfig.INDEX_URL or ZxConfig.DIRECT_INDEX_URL
        index_link = f"{index_base.rstrip('/')}/{parent_id}" if index_base and parent_id else ""
        await message.reply_text(
            "◈ <b>Google Drive Upload Complete</b>\n────────────────────────\n"
            f"├ Name : <code>{safe_name(display)}</code>\n"
            f"├ Size : {format_size(uploaded)}\n"
            f"├ Drive : {links[0] if links else 'Uploaded'}\n"
            + (f"└ Index : {index_link}\n" if index_link else "")
        )
    elif getattr(args, "clink", False):
        reporter.task.update(destination="clink", mode="#Cloud Link", stage="Uploading")
        task["clink_outcomes"], uploaded = await upload_files_to_hosts(
            files, uid=uid, user_data=user_data, reporter=reporter
        )
    else:
        uploaded = await upload_files(
            files, message=message, user_data=user_data, reporter=reporter,
            work_dir=work_dir, source_kind=kind,
            delivery_info=task.setdefault("delivery_info", {}),
        )
    if len(files) > 1:
        display = f"{display} ({len(files)} files)"
    return display, uploaded


async def _run_leech(message, args, url, media_msg, task):
    gid = task["gid"]
    user_mention = task["user_mention"]
    root = os.path.abspath(os.path.join("downloads", gid))
    start_time = time.time()
    try:
        await status_manager.add(task, message)
        display, uploaded = await _process_and_upload(
            message, args, url, media_msg, task, TaskProgress(task), root
        )
        await status_manager.remove(gid)
        if "clink_outcomes" in task:
            lines = [
                "◈ <b>Cloud Link Conversion Complete</b>",
                "────────────────────────",
                f"├ Name : <code>{safe_name(display)}</code>",
                f"├ Size : {format_size(uploaded)}",
            ]
            for name, link, error in task["clink_outcomes"]:
                if link:
                    lines.append(
                        f"├ {html.escape(name)} : "
                        f"<a href=\"{html.escape(link, quote=True)}\">Download</a>"
                    )
                else:
                    lines.append(
                        f"├ {html.escape(name)} : <code>Failed: {safe_name(error)}</code>"
                    )
            lines.append(f"└ User : {user_mention}")
            await message.reply_text("\n".join(lines), disable_web_page_preview=True)
        else:
            await send_task_completed(
                message, file_name=display, total_size=uploaded,
                mode="#GDrive" if task.get("destination") == "gdrive" else "#Leech",
                started=start_time, user_mention=user_mention,
                reply_markup=delivery_keyboard(task.get("delivery_info")),
            )
    except asyncio.CancelledError:
        pass  # /cancel_ already confirmed it
    except Exception as e:
        if task.get("cancelled"):
            return
        LOGGER.error(f"Leech Error [{gid}]: {e}", exc_info=True)
        stage = task.get("stage", "Processing")
        await status_manager.remove(gid)
        try:
            await send_task_failed(message, file_name=task.get("file_name"), stage=stage, reason=e, user_mention=user_mention)
        except Exception:
            pass
    finally:
        await status_manager.remove(gid)
        shutil.rmtree(root, ignore_errors=True)


def _spawn_direct_task(message, args, url, media_msg, mirror=False, clink=False):
    task = _direct_task(message, args, url, media_msg, mirror, clink)
    transfer_args = replace(args, mirror=mirror, clink=clink)
    runner = asyncio.create_task(_run_leech(message, transfer_args, url, media_msg, task))
    task["runner"] = runner
    _RUNNERS.add(runner)
    runner.add_done_callback(_RUNNERS.discard)


async def _bulk_sources(message, args, first_url="", first_media=None):
    sources = args.links or []
    if sources:
        selected = sources[:args.bulk] if args.bulk else sources
        return [(url, None) for url in selected]
    reply = message.reply_to_message
    if reply and args.bulk:
        output = []
        for offset in range(args.bulk):
            candidate = await ZxClient.bot.get_messages(message.chat.id, reply.id + offset)
            if not candidate or getattr(candidate, "empty", False):
                break
            kind, media = get_media(candidate)
            if kind:
                output.append(("", candidate))
                continue
            text = candidate.text or candidate.caption or ""
            found = re.search(r"https?://\S+", text)
            if found:
                output.append((found.group(0).rstrip(")]>., "), None))
        return output
    if first_url or first_media:
        return [(first_url, first_media)]
    return []


def _spawn_bulk_direct(message, args, sources, mirror=False, clink=False):
    async def run_sequentially():
        for url, media_msg in sources:
            task = _direct_task(message, args, url, media_msg, mirror, clink)
            task["runner"] = asyncio.current_task()
            await _run_leech(
                message, replace(args, link=url, mirror=mirror, clink=clink),
                url, media_msg, task,
            )
            if task.get("cancelled"):
                break

    runner = asyncio.create_task(run_sequentially())
    _RUNNERS.add(runner)
    runner.add_done_callback(_RUNNERS.discard)


def _direct_task(message, args, url, media_msg, mirror=False, clink=False):
    gid = f"zx{uuid.uuid4().hex[:6]}"
    user_mention = message.from_user.mention if message.from_user else "User"
    if media_msg:
        file_name = media_filename(*get_media(media_msg))
    else:
        file_name = name_from_url(url, f"zx_file_{gid}")
    return {
        "gid": gid, "chat_id": message.chat.id, "cancelled": False,
        "file_name": file_name, "user_mention": user_mention,
        "engine_kind": "aria2",
        "destination": "gdrive" if mirror else "clink" if clink else "leech",
        "mode": "#GDrive" if mirror else "#Cloud Link" if clink else "#Leech",
        "started_at": time.time(),
        "stage": "Initializing", "source_message": message,
        "delivery_info": {},
    }


def load_leech_handlers():
    bot = ZxClient.bot
    suffix = ZxConfig.CMD_SUFFIX

    @bot.on_message(filters.command([f"leech{suffix}", "l"]))
    async def leech_cmd(_, message):
        if not is_authorized(message):
            return await message.reply_text(
                "◈ <b>𝗭𝘅𝗭𝗼𝗻𝗲 𝗔𝗰𝗰𝗲𝘀𝘀 𝗗𝗲𝗻𝗶𝗲𝗱</b>\n"
                "────────────────────────\n"
                "┌ Status : Unauthorized User / Chat\n"
                "└ Action : Contact owner for access"
            )

        if ZxConfig.DISABLE_LEECH:
            return await message.reply_text(_notice("└ Leech feature is currently disabled by Owner."))

        try:
            # A media message carries the command in .caption, not .text
            args = parse_leech_args(message.text or message.caption)
        except ValueError as e:
            return await message.reply_text(_notice(f"└ {e}"))

        url, media_msg = _find_source(message, args)
        if not url and not media_msg and not args.bulk:
            return await message.reply_text(_usage(suffix))
        sources = await _bulk_sources(message, args, url, media_msg)
        if args.bulk or len(sources) > 1:
            if not sources:
                return await message.reply_text(_notice("└ No links or media found in the requested messages."))
            _spawn_bulk_direct(message, args, sources)
            return await message.reply_text(_notice(f"└ Started {len(sources)} sequential leech task(s)."))
        if args.select:
            token = uuid.uuid4().hex[:8]
            pin = f"{random.randint(1000, 9999)}"
            PENDING_SELECTION[token] = (message, args, url, media_msg, False, time.time())
            rows = [
                [InlineKeyboardButton("✅ Source 1", callback_data=f"dl_sel_toggle_{token}_0")],
                [InlineKeyboardButton("Select All", callback_data=f"dl_sel_all_{token}"), InlineKeyboardButton("Done / Start", callback_data=f"dl_sel_start_{token}")],
                [InlineKeyboardButton("Close / Cancel", callback_data=f"dl_sel_close_{token}")],
            ]
            return await message.reply_text(
                f"◈ <b>Interactive File Selection</b>\n────────────────────────\n"
                f"├ Pincode : <code>{pin}</code>\n└ Source : <code>{url or 'Replied media'}</code>",
                reply_markup=InlineKeyboardMarkup(rows),
            )
        _spawn_direct_task(message, args, url, media_msg)

    @bot.on_message(filters.command([f"mirror{suffix}", "m"]))
    async def mirror_cmd(_, message):
        if not is_authorized(message):
            return await message.reply_text("◈ <b>Access Denied</b>\n└ Unauthorized user/chat.")
        if ZxConfig.DISABLE_MIRROR:
            return await message.reply_text(_notice("└ Mirror feature is currently disabled by Owner."))
        try:
            args = parse_leech_args(message.text or message.caption)
        except ValueError as e:
            return await message.reply_text(_notice(f"└ {e}"))
        uid = message.from_user.id if message.from_user else 0
        user_data = DbManager.get_user_data(uid)
        if not _mirror_configured(uid, user_data):
            return await message.reply_text(
                "◈ <b>Google Drive Not Configured</b>\n────────────────────────\n"
                "└ Set token.pickle or gdrive_id in /usetting → Add Files or Mirror/Leech Settings."
            )
        url, media_msg = _find_source(message, args)
        if not url and not media_msg and not args.bulk:
            return await message.reply_text(_notice("└ Reply to a file/link or provide an HTTP/HTTPS URL."))
        if args.select:
            token = uuid.uuid4().hex[:8]
            pin = f"{random.randint(1000, 9999)}"
            PENDING_SELECTION[token] = (message, args, url, media_msg, True, time.time())
            rows = [
                [InlineKeyboardButton("✅ Source 1", callback_data=f"dl_sel_toggle_{token}_0")],
                [InlineKeyboardButton("Select All", callback_data=f"dl_sel_all_{token}"), InlineKeyboardButton("Done / Start", callback_data=f"dl_sel_start_{token}")],
                [InlineKeyboardButton("Close / Cancel", callback_data=f"dl_sel_close_{token}")],
            ]
            return await message.reply_text(
                f"◈ <b>Interactive Mirror Selection</b>\n────────────────────────\n"
                f"├ Pincode : <code>{pin}</code>\n└ Source : <code>{url or 'Replied media'}</code>",
                reply_markup=InlineKeyboardMarkup(rows),
            )
        sources = await _bulk_sources(message, args, url, media_msg)
        if args.bulk or len(sources) > 1:
            if not sources:
                return await message.reply_text(_notice("└ No links or media found in the requested messages."))
            _spawn_bulk_direct(message, args, sources, mirror=True)
            return await message.reply_text(_notice(f"└ Started {len(sources)} sequential mirror task(s)."))
        _spawn_direct_task(message, args, url, media_msg, mirror=True)

    @bot.on_message(filters.command([f"clink{suffix}"]))
    async def clink_cmd(_, message):
        if not is_authorized(message):
            return await message.reply_text("◈ <b>Access Denied</b>\n└ Unauthorized user/chat.")
        try:
            args = parse_leech_args(message.text or message.caption)
        except ValueError as exc:
            return await message.reply_text(_notice(f"└ {exc}"))
        user_data = DbManager.get_user_data(message.from_user.id)
        enabled = [
            key for key in ("gofile", "pixeldrain", "buzzheavier", "devuploads", "vikingfile", "streamwish")
            if user_data.get(f"clink_{key}_enabled") and user_data.get(f"clink_{key}_credential")
        ]
        if not enabled:
            return await message.reply_text(
                "◈ <b>No Cloud Link Hosts Enabled</b>\n────────────────────────\n"
                "└ Open /usetting → Tools (Convert), turn ON at least one host and set its API key."
            )
        url, media_msg = _find_source(message, args)
        if not url and not media_msg and not args.bulk:
            return await message.reply_text(
                "Use <code>/clink https://file-url</code> or reply to Telegram media with /clink."
            )
        sources = await _bulk_sources(message, args, url, media_msg)
        if args.bulk or len(sources) > 1:
            _spawn_bulk_direct(message, args, sources, clink=True)
            return await message.reply_text(_notice(f"└ Started {len(sources)} sequential Cloud Link task(s)."))
        _spawn_direct_task(message, args, url, media_msg, clink=True)

    @bot.on_callback_query(filters.regex(r"^dl_sel_"))
    async def direct_selection_callback(_, query):
        parts = query.data.split("_")
        action, token = parts[2], parts[3]
        pending = PENDING_SELECTION.get(token)
        if not pending:
            return await query.answer("Selection expired.", show_alert=True)
        message, args, url, media_msg, mirror, created = pending
        if time.time() - created > 60:
            PENDING_SELECTION.pop(token, None)
            return await query.answer("Selection expired.", show_alert=True)
        if action == "close":
            PENDING_SELECTION.pop(token, None)
            await query.message.delete()
            return await query.answer("Cancelled")
        if action == "start":
            PENDING_SELECTION.pop(token, None)
            await query.message.delete()
            _spawn_direct_task(message, args, url, media_msg, mirror=mirror)
            return await query.answer("Started")
        return await query.answer("Selection updated")
