#!/usr/bin/env python3
"""Local StudentAge Studio backend for installed game and mod files."""
from __future__ import annotations
from storage_paths import game_cache, auxiliary_cache

import argparse
import base64
from plain import clone, same
import gc
import hashlib
import hmac
import html
import io
import itertools
import json
import mimetypes
import math
import os
import re
import secrets
import shutil
import signal
import socket
import struct
import subprocess
import sys
import threading
import tempfile
import time
import urllib.parse
import warnings
from dataclasses import dataclass
from contextlib import nullcontext, contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

# The macOS app bundle is signed. Keep Python and its asset workers from
# creating bytecode files inside the installed resources while they run.
sys.dont_write_bytecode = True
os.environ['PYTHONDONTWRITEBYTECODE'] = '1'
sys.path.insert(0, str(Path(__file__).resolve().parent))
import save_review
import references
import wording
import gameplay_features
import original_mode
from portraits import expression_status, native_cache_faces
from platform_support import lock_file as lock_file_acquire, unlock_file, worker_command, process_options, quiet_command, reveal_file, replace_file, file_fingerprint, same_bundle
from game_locator import GameLocations, settings_path, local_mod_candidates, preferred_mods_path, is_workshop_path
from error_logs import ErrorLogs
from startup import StartupPreparation
from media_warmup import MediaWarmup
from record_ids import RecordIds
from asset_catalog import AssetCatalog
from social import SocialEditor
from space import SpaceEditor
from backups import ModBackups
from mod_copy import excluded_entry, stable_copy
from condition_library import UserConditionPresets, named_entries
import workshop_publish

try:
    from PIL import Image, ImageOps, UnidentifiedImageError
except ImportError:
    Image = None

TABLES = {
    "talks": "TalkCfg.json", "events": "EvtCfg.json", "options": "OptionCfg.json",
    "persons": "PersonCfg.json", "faces": "ModFaceCfg.json", "backgrounds": "BgCfg.json", "cgs": "CGCfg.json", "papers": "PaperCfg.json",
    "actions": "ActionCfg.json", "actionEvents": "ActionEvtCfg.json", "interactions": "InteractCfg.json", "giftEvents": "GiftEvtCfg.json", "minigameActions": "MinigameActionCfg.json",
}
TALK_FIELDS = {"nextTalk", "nextTalk2", "talkId", "talkId2", "startTalks", "finishTalk", "failTalk", "startTalk", "winTalk", "loseTalk", "talk"}
MAX_JSON = 96 * 1024 * 1024
ADDITIVE = {'/api/bench-new', '/api/bench-talk-new', '/api/bench-link', '/api/bench-dialogue', '/api/image-import', '/api/audio-import', '/api/manifest-cover', '/api/video-library-import', '/api/video-settings', '/api/goals-save', '/api/asset-catalog-import'}
MAX_IMAGE = 24 * 1024 * 1024
# Positive-only cache for audio converter lookups (negatives re-resolve).
_afconvert_path = None
_ffmpeg_path = None
DRIVE = Path.home() / "Library/Application Support/CrossOver/Bottles/Steam/drive_c"
DEFAULT_MODS = DRIVE / "users/crossover/AppData/LocalLow/PakyiGame/StudentAge/Mods"
DEFAULT_WORKSHOP = DRIVE / "Program Files (x86)/Steam/steamapps/workshop/content/1991040"
DEFAULT_GAME = DRIVE / "Program Files (x86)/Steam/steamapps/common/StudentAge"
if os.name == "nt":
    DEFAULT_MODS = preferred_mods_path(local_mod_candidates())
    DEFAULT_GAME = Path(os.environ.get("ProgramFiles(x86)", "C:/Program Files (x86)")) / "Steam/steamapps/common/StudentAge"
    DEFAULT_WORKSHOP = DEFAULT_GAME.parent.parent / "workshop/content/1991040"


class ApiError(Exception):
    def __init__(self, message, status=400, code="invalid_request"):
        super().__init__(message)
        self.message, self.status, self.code = message, status, code


class DraftConfigurationError(ApiError):
    """A semantic draft issue, distinct from file reads or request parsing."""


def json_bytes(value):
    # One complete top-level record per line. Keep the C encoder for nested data;
    # recursive indent formatting is disproportionately costly for large CFG maps.
    if isinstance(value, dict) and value and all(isinstance(k, str) for k in value):
        encode = lambda v: json.dumps(v, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
        return ("{\n" + ",\n".join("  " + encode(k) + ": " + encode(v) for k, v in value.items()) + "\n}\n").encode("utf-8")
    return (json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False) + "\n").encode("utf-8")


def compatible_json(text):
    """Match the game's Newtonsoft comment/trailing-comma syntax without touching strings."""
    try:
        json.loads(text, strict=False)
        return text  # plain JSON has nothing to strip, and looking for it costs many times a parse
    except (ValueError, RecursionError):
        return strip_json(text)


def strip_json(text):
    strings = r'"(?:\\.|[^"\\])*"'
    text = re.sub(strings + r'|//[^\r\n]*|/\*[\s\S]*?\*/',
                  lambda match: match[0] if match[0].startswith('"') else re.sub(r'[^\r\n]', ' ', match[0]), text)
    return re.sub(strings + r'|,(?=\s*[}\]])', lambda match: match[0] if match[0].startswith('"') else ' ', text)


def load_compatible_json(text):
    """Recover only missing separators before an explicit field on a new line."""
    text = strip_json(text)
    field = re.compile(r'"(?:\\.|[^"\\])*"[ \t\r\n]*:')
    # Re-decoding establishes that the preceding value is complete. Bound the
    # retries and total input scanned so a damaged large file cannot loop forever.
    budget = max(1, min(64, 4 * MAX_JSON // max(1, len(text))))
    for attempt in range(budget + 1):
        try:
            return json.loads(text, strict=False, parse_constant=lambda value: (_ for _ in ()).throw(ValueError(value)))
        except json.JSONDecodeError as error:
            if attempt == budget or error.msg != "Expecting ',' delimiter" or not field.match(text, error.pos):
                raise
            start = error.pos
            while start and text[start - 1] in ' \t\r\n':
                start -= 1
            if not any(c in '\r\n' for c in text[start:error.pos]):
                raise
            # Insert outside strings, before whitespace; original line numbers
            # and the next field's column remain intact for any later error.
            text = text[:start] + ',' + text[start:]


def _json_line_col(text, pos):
    line = text.count("\n", 0, pos) + 1
    col = pos - (text.rfind("\n", 0, pos) + 1) + 1
    return line, col


def analyze_json_text(text, repair=False, max_fixes=64, keep=None):
    """Locate syntax errors in the user's own text and optionally repair the safe ones.

    Comments and trailing commas are accepted like the game's Json.NET reader.
    Positions always refer to the text as the user sees it: the tolerant copy keeps
    every character position, and the repair inserts commas without moving lines.
    Only a missing separator before a field name, or before an object/array that
    starts on its own line, is repaired; nothing is guessed for other errors.
    keep: a list that receives the parsed value, for callers that would parse the same text again.
    """
    text = str(text or "")
    if text.startswith("\ufeff"):
        text = text[1:]
    decoder = lambda value: json.loads(value, strict=False, parse_constant=lambda v: (_ for _ in ()).throw(ValueError(v)))
    try:
        value = decoder(text)
        if keep is not None:
            keep.append(value)
        return {"valid": True, "errors": [], "fixes": [], **({"text": text} if repair else {})}
    except (ValueError, RecursionError):
        pass
    work = strip_json(text)
    field = re.compile(r'"(?:\\.|[^"\\])*"[ \t\r\n]*:')
    errors, fixes, inserts = [], [], []
    # Same shape as load_compatible_json: small documents keep the full repair
    # budget, while a damaged huge file cannot hold the lock for dozens of
    # full re-parses.
    budget = min(max_fixes, 4 * MAX_JSON // max(1, len(text))) if repair else 0
    for attempt in range(budget + 1):
        try:
            decoder(work)
            valid = True
            break
        except json.JSONDecodeError as error:
            valid = False
            original_pos = error.pos - sum(1 for offset in inserts if offset < error.pos)
            line, col = _json_line_col(text, original_pos)
            entry = {"line": line, "col": col, "pos": original_pos, "message": wording.json_fault(error), "raw": error.msg, "fixLine": line, "fixCol": col}
            start = error.pos
            while start and work[start - 1] in " \t\r\n":
                start -= 1
            if error.msg == "Expecting ',' delimiter":
                fix_pos = start - sum(1 for offset in inserts if offset < start)
                entry["fixLine"], entry["fixCol"] = _json_line_col(text, fix_pos)
                newline = any(c in "\r\n" for c in work[start:error.pos])
                nxt = work[error.pos:error.pos + 1]
                if newline and (field.match(work, error.pos) or nxt in "{["):
                    entry["fixable"] = True
                    if attempt < budget:
                        work = work[:start] + "," + work[start:]
                        inserts.append(start)
                        fixes.append({"line": entry["fixLine"], "col": entry["fixCol"], "kind": "comma"})
                        continue
            errors.append(entry)
            break
        except (ValueError, RecursionError) as error:  # a value no table can hold, such as NaN, or too many brackets
            valid, raw = False, str(error)
            pos = next((m.start() for m in re.finditer(r'"(?:\\.|[^"\\])*"|' + re.escape(raw), work) if m[0] == raw), 0)
            line, col = _json_line_col(text, pos := pos - sum(1 for offset in inserts if offset < pos))
            errors.append({"line": line, "col": col, "pos": pos, "message": "无法解析：" + wording.json_fault(error), "raw": raw, "fixLine": line, "fixCol": col})
            break
    else:
        valid = False
    result = {"valid": valid, "errors": errors, "fixes": fixes}
    if repair:
        repaired = text
        for offset in sorted(inserts, reverse=True):
            original = offset - sum(1 for other in inserts if other < offset)
            repaired = repaired[:original] + "," + repaired[original:]
        result["text"] = repaired
    return result


damaged_notes = {}  # the editor's own files beside a mod that could not be read: {path: the state that was kept}


def _note_damaged(path, fallback):
    """The editor's notes beside a mod (order of the lines, storylines, sounds …) never keep it closed or stop a save.
    A damaged file counts as empty; a copy is kept where neither publishing nor the next save touches it."""
    try:
        stamp = (path.stat().st_mtime_ns, path.stat().st_size)
        if damaged_notes.get(str(path)) != stamp:
            data = path.read_bytes()
            kept = path.parent / 'Backups/damaged' / (hashlib.sha256(data).hexdigest()[:10] + '-' + path.name)
            if not kept.exists():
                kept.parent.mkdir(parents=True, exist_ok=True)
                kept.write_bytes(data)
            damaged_notes[str(path)] = stamp
    except OSError:
        damaged_notes.setdefault(str(path), None)
    return clone(fallback)


def read_json(path, fallback=None, sound=None):
    """sound: what else must hold for a file of the editor's own to count as whole.
    The record of changes to the original game stays strict: without it they could not be taken back."""
    own = path.parent.name == 'StudentAgeStudio' and isinstance(fallback, dict) and path.name != 'original-edits.json'
    try:
        value = _read_json(path, fallback)
    except ApiError as error:
        if own and error.code == 'invalid_request': return _note_damaged(path, fallback)
        raise
    if own:
        if not isinstance(value, dict) or sound and not sound(value): return _note_damaged(path, fallback)
        if damaged_notes: damaged_notes.pop(str(path), None)
    return value


def sound_index(value):
    """Whether the record of imported sounds has the shape everything that reads it expects."""
    return isinstance(value.get('previews'), dict) and all(isinstance(row, dict) for row in value['previews'].values())


def _read_json(path, fallback=None):
    try:
        try: path.stat()
        except FileNotFoundError: return clone(fallback)
        # Json.NET-written mods may contain literal control characters inside dialogue strings.
        text = ''
        text = path.read_text(encoding="utf-8-sig")
        try:
            return json.loads(text, strict=False, parse_constant=lambda value: (_ for _ in ()).throw(ValueError(value)))
        except json.JSONDecodeError:
            return load_compatible_json(text)
    except MemoryError:
        raise ApiError("读取配置时系统内存不足，请释放内存后重试：" + str(path), 503, "file_memory")
    except PermissionError:
        raise ApiError("无法读取配置，请检查此文件的访问权限：" + str(path), 403, "file_permission")
    except OSError:
        raise ApiError("无法读取配置，请检查文件是否仍存在或被其他程序占用：" + str(path), 422, "file_unavailable")
    except (UnicodeError, ValueError, RecursionError) as error:
        position = '（' + (wording.why(error) if isinstance(error, UnicodeError) else wording.json_fault(error)) + '）'
        if isinstance(error, json.JSONDecodeError):
            position = '（第 ' + str(error.lineno) + ' 行，第 ' + str(error.colno) + ' 列）'
        if not isinstance(error, UnicodeError):
            try:
                # Report the first error that blocks reading, after the safe comma
                # repairs the tolerant loader would apply; mention repairable ones.
                analysis = analyze_json_text(text, repair=True)
                found = analysis.get('errors') or []
                if found:
                    first = found[0]
                    position = '（第 ' + str(first['line']) + ' 行，第 ' + str(first['col']) + ' 列：' + first['message'] + ('；应在第 ' + str(first['fixLine']) + ' 行，第 ' + str(first['fixCol']) + ' 列补上' if (first['fixLine'], first['fixCol']) != (first['line'], first['col']) else '') + ('；另有 ' + str(len(analysis.get('fixes') or [])) + ' 处缺少逗号可在「JSON 编码」窗口一键修复' if analysis.get('fixes') else '') + '）'
            except Exception:
                pass
        raise ApiError("配置文件不是有效 JSON，请先修复该文件：" + path.name + position, 422)


def inside(path, root, _root_resolved=None):
    # Hot loops (revision scans) pre-resolve the stable root once; every other
    # caller keeps the two-argument form with identical semantics.
    try:
        resolved = _root_resolved if _root_resolved is not None else root.resolve()
        path.resolve().relative_to(resolved)
        return True
    except (ValueError, OSError, RuntimeError):
        return False


def safe_path(root, relative):
    relative = str(relative).replace("\\", "/")
    if not relative or relative.startswith("/") or ":" in relative or "\x00" in relative:
        raise ApiError("文件路径无效。")
    parts = Path(relative).parts
    if any(part in ("..", ".") for part in parts):
        raise ApiError("文件路径不能越过模组目录。")
    path = root.joinpath(*parts)
    if not inside(path, root):
        raise ApiError("文件路径不能越过模组目录。", 403)
    return path


def atomic_write(path, data, fsync=True):
    # fsync=False is reserved for recomputable indexes (hash tables, warmup
    # attempts/manifests): crash windows only trigger a re-warm with identical
    # eventual content. All user Mod data keeps fsync=True.
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name("." + path.name + "." + secrets.token_hex(8) + ".tmp")
    try:
        with temporary.open("xb") as stream:
            stream.write(data)
            stream.flush()
            if fsync:
                os.fsync(stream.fileno())
        replace_file(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


def valid_id(value):
    if isinstance(value, bool):
        return False
    if isinstance(value, str):
        return 0 < len(value) <= 10 and value.isascii() and value.isdigit() and value[0] != '0' and int(value) <= 2147483647
    return isinstance(value, int) and 0 < value <= 2147483647


def premise_command_pair(value, writer=False):
    if not isinstance(value, list) or len(value) < 5:
        return None
    try:
        code, mode, event, slot = (int(float(n)) for n in value[:4])
    except (ValueError, TypeError, OverflowError):
        return None
    if (code == 50 and mode in (2, 20)) or (not writer and code == 111):
        return event, slot
    return None


def premise_writers(value):
    pair = premise_command_pair(value, True)
    if pair is not None: return {pair}
    children = value.values() if isinstance(value, dict) else value if isinstance(value, list) else []
    result = set()
    for child in children: result.update(premise_writers(child))
    return result


def strip_premise_commands(value, pairs):
    if isinstance(value, dict):
        for key in value: value[key] = strip_premise_commands(value[key], pairs)
    elif isinstance(value, list):
        value[:] = [strip_premise_commands(child, pairs) for child in value if premise_command_pair(child) not in pairs]
    return value


def reconcile_premises(state, previous, maps, original):
    """Remove deleted named definitions and their commands in one transaction."""
    old = previous.get('premises', {})
    incoming = state.setdefault('premises', clone(old))
    if not isinstance(old, dict) or not isinstance(incoming, dict): raise ApiError('前提列表格式无效。')
    # No named definitions or pending removals means there is nothing to reconcile.
    if not old and not incoming and not previous.get('deletedPremisePairs'):
        state['deletedPremisePairs'] = []
        return set()
    before, after = premise_writers(original), premise_writers(maps)
    deleted = {tuple(pair) for pair in previous.get('deletedPremisePairs', []) if isinstance(pair, list) and len(pair) == 2}
    for key, premise in list(incoming.items()):
        pair = (premise.get('eventId'), premise.get('slot'))
        removed_event = str(pair[0]) in original.get('EvtCfg.json', {}) and str(pair[0]) not in maps.get('EvtCfg.json', {})
        if removed_event or pair in before - after or (pair in deleted and pair not in after):
            incoming.pop(key)
            deleted.add(pair)
    for key, premise in old.items():
        if key not in incoming: deleted.add((premise.get('eventId'), premise.get('slot')))
    # Undo can explicitly restore a definition along with its writer.
    deleted -= {(p.get('eventId'), p.get('slot')) for p in incoming.values()}
    if deleted:
        strip_premise_commands(maps, deleted)
        strip_premise_commands(state, deleted)
    state['deletedPremisePairs'] = [list(pair) for pair in sorted(deleted)]
    return deleted


def premise_pairs(value):
    """Find native event-save storage addressed by effects or conditions."""
    result, stack = set(), [value]
    while stack:
        node = stack.pop()
        if isinstance(node, dict):
            if "eventId" in node and "slot" in node:
                pair = (node["eventId"], node["slot"])
                if all(isinstance(x, (int, float)) and not isinstance(x, bool) and math.isfinite(x) and x == int(x) for x in pair):
                    result.add(tuple(int(x) for x in pair))
            stack.extend(node.values())
        elif isinstance(node, list):
            if len(node) >= 5 and all(isinstance(x, (int, float)) and not isinstance(x, bool) and math.isfinite(x) for x in node[:5]):
                try:
                    # Effects use float[]; conditions use double[]. Both consume a prefix.
                    native = [int(struct.unpack("f", struct.pack("f", x))[0]) for x in node[:4]]
                    if native[0] == 50 and native[1] in (2, 20):
                        result.add(tuple(native[2:4]))
                    if int(node[0]) == 111:
                        result.add((int(node[2]), int(node[3])))
                except (OverflowError, ValueError):
                    pass
                stack.extend(node[5:])
            else:
                stack.extend(node)
    return result


def validate_map(value, name, allow_zero=False):
    if not isinstance(value, dict):
        raise ApiError(name + " 必须是以编号为键的配置表。")
    for key, row in value.items():
        if (not valid_id(key) and not (allow_zero and key == "0")) or not isinstance(row, dict) or row.get("id") != int(key) or isinstance(row.get("id"), bool):
            raise ApiError(name + " 中的编号必须为正整数，并与该条内容自身的编号一致。")
    return value


def normalize_loaded_map(value, name):
    """Validate once, sharing intact rows and repairing only mismatched native ids."""
    if not isinstance(value, dict):
        raise ApiError(name + " 必须是以编号为键的配置表。")
    mismatches = 0
    for key, row in value.items():
        if (not valid_id(key) and key != "0") or not isinstance(row, dict):
            raise ApiError(name + " 中的编号必须为正整数，并与该条内容自身的编号一致。")
        ident = int(key)
        if key != "0" and row.get("id") != ident:
            value[key] = {**row, "id": ident}
            mismatches += 1
        elif row.get("id") != ident or isinstance(row.get("id"), bool):
            raise ApiError(name + " 中的编号必须为正整数，并与该条内容自身的编号一致。")
    return value, mismatches


def native_submission_rows(rows, table):
    """Repair only submitted records, including old browser drafts; no disk scan."""
    if not isinstance(rows, dict): return rows, []
    from native_condition_migration import migrate_row
    result, converted, unresolved, positions = rows, 0, 0, []
    for key, row in rows.items():
        revised, count, issues = migrate_row(row, include_social=table == 'EvtCfg')
        if revised is not row:
            if result is rows: result = dict(rows)
            result[key] = revised
        converted += count; unresolved += len(issues)
        if issues and len(positions) < 5: positions.append(table + ' #' + str(key))
    notes = []
    if converted: notes.append(table + '：已将本次提交中的 ' + str(converted) + ' 处旧数值条件改为原版条件。')
    if unresolved: notes.append(table + '：' + str(unresolved) + ' 处旧条件无法等价转换，已保留，请手动修改。位置：' + '、'.join(positions))
    return result, notes


def native_submission_payload(payload):
    result, notes = payload, []
    for alias, filename in TABLES.items():
        if alias not in payload: continue
        rows, warnings_list = native_submission_rows(payload[alias], filename[:-5])
        notes.extend(warnings_list)
        if rows is not payload[alias]:
            if result is payload: result = dict(payload)
            result[alias] = rows
    patch = payload.get('talkPatch')
    if isinstance(patch, dict) and 'upsert' in patch:
        rows, warnings_list = native_submission_rows(patch['upsert'], 'TalkCfg')
        notes.extend(warnings_list)
        if rows is not patch['upsert']:
            if result is payload: result = dict(payload)
            result['talkPatch'] = {**patch, 'upsert': rows}
    return result, notes


def repair_map(value, name, allow_zero=False, warnings=None):
    """Saving is never refused over row numbering: keys and row ids are reconciled and reported."""
    if not isinstance(value, dict):
        raise ApiError(name + " 必须是以编号为键的配置表。")
    result, notes = {}, []
    for key, row in value.items():
        if not isinstance(row, dict):
            result[key] = row; notes.append(str(key) + ' 不是记录'); continue
        key_ok = valid_id(key) or (allow_zero and key == "0")
        ident = row.get("id")
        if key_ok and not isinstance(ident, bool) and ident == int(key):
            result[key] = row; continue
        if valid_id(ident) and str(ident) not in value and str(ident) not in result:
            # The id typed inside the row wins: the row moves to that number.
            notes.append('编号 ' + str(key) + ' 已改为内容中填写的 ' + str(ident)); key = str(ident)
        elif key_ok:
            row = {**row, "id": int(key)}; notes.append('编号 ' + str(key) + ' 的内容中填写了其他编号，已改为一致')
        else:
            notes.append(str(key) + ' 不是有效编号，已按原样保留')
        result[key] = row
    if notes and warnings is not None:
        warnings.append(name + ' 有 ' + str(len(notes)) + ' 处编号不一致，已自动修正：' + '；'.join(notes[:5]) + ('…' if len(notes) > 5 else ''))
    return result


def flat_deletions(value):
    """Accept legacy flat markers and native event-bucket markers without mistaking event IDs for talk IDs."""
    result = {}
    def visit(node):
        if not isinstance(node, dict):
            return
        for key, entry in node.items():
            if isinstance(entry, dict):
                visit(entry)
            elif valid_id(key) and isinstance(entry, list):
                if any(not valid_id(target) for target in entry):
                    raise ApiError("删除记录中存在无效跳转，请检查 deleted-talks.json。", 422)
                result[str(key)] = [int(target) for target in entry]
    visit(value)
    return result


def nested_deletions(flat):
    result = {}
    for key in sorted(flat, key=int):
        result.setdefault(str(int(key) // 1000), {})[str(key)] = list(flat[key])
    return result


def tombstones(value, rows):
    """The deleted lines among the records. Where a line has been written again since, by the game's own editor or another program, it is there."""
    spoken = lambda row: isinstance(row, dict) and (bool(str(row.get('content') or '').strip()) or any(row.get(f) for f in ('effect', 'effect2', 'option', 'check', 'screenEffect', 'miniGame', 'roles')))
    return {key: entry for key, entry in flat_deletions(value).items() if not spoken((rows or {}).get(key))}


def inert_talk(ident, targets):
    row = {field: [] for field in ("check", "effect", "effect2", "highlights", "miniGame", "nextTalk2", "option",
                                      "replace", "roleIds", "roles", "screenEffect", "vocals")}
    row.update({"id": int(ident), "content": "", "nextTalk": list(targets), "audio": 0, "bg": 0,
                "maxoptions": 0, "roleName": None, "showTxt": None, "time": 0})
    return row


def display_name(value, fallback="新建模组"):
    if not isinstance(value, str):
        return fallback
    result = "".join(character for character in value.strip() if ord(character) >= 32)
    return result[:100] or fallback


@dataclass(frozen=True)
class Project:
    id: str
    path: Path
    readonly: bool
    name: str
    package: str
    original_mode: bool = False

    def public(self):
        return {"id": self.id, "name": self.name, "path": str(self.path), "readOnly": self.readonly,
                "packageId": self.package, "source": "workshop" if self.readonly else "local", "originalMode": self.original_mode}


class StudioStore:
    def __init__(self, mods=DEFAULT_MODS, workshop=DEFAULT_WORKSHOP, game=DEFAULT_GAME, extra_mods=(), asset_settings_path=None, backup_root=None, migrate_cache=True):
        self.mods = Path(mods).expanduser().resolve()
        self.workshop = Path(workshop).expanduser().resolve()
        self.game = Path(game).expanduser().resolve()
        from storage_paths import prepare_game_cache
        if migrate_cache: prepare_game_cache(self.game)
        self.extra_mods = [Path(path).expanduser().resolve() for path in extra_mods if not is_workshop_path(path, self.workshop)]
        self.lock = threading.RLock()
        self.backups = ModBackups(self, sys.modules[__name__], backup_root)
        self._catalog_stamp = self._catalog_tried = None
        self._core_catalog_source = None
        self._catalog_cache = {}
        self._native_rounds = None, {}  # (state of the original tables, what native_rounds has worked out from them)
        # Startup preparation, location polling and asset requests may all ask for
        # the catalog at once; one load at a time keeps the memory peak single.
        self._catalog_lock = threading.RLock()
        self._read_context = threading.local()
        self.watching = threading.local()  # .step: the assistant's tool call this thread is carrying out, see assistant_changes
        self._revision_cache = {}
        self._revision_seen = {}
        self._revision_file_digests = {}
        self._portrait_person_cache = {}
        self._reference_plans = {}
        self._workshop_tables = {}
        self._features = None
        self.asset_catalog = AssetCatalog(self, sys.modules[__name__], asset_settings_path or os.environ.get('STUDIO_ASSET_FOLDER_SETTINGS'))
        self._orphan_cleanup_done = set()
        self._project_paths = {}
        self._project_metadata = {}
        self._project_index_path = auxiliary_cache(self.asset_catalog.settings_path.parent, 'AssetCache/project-paths-v1.json')
        self._project_index_roots = [str(self.mods), str(self.workshop), *map(str, self.extra_mods)]
        self._project_index_saved = None
        from project_preferences import ProjectPreferences
        self.project_preferences = ProjectPreferences(self, sys.modules[__name__])
        self.active_project_id = None
        self._load_project_paths()
        self.social = SocialEditor(self, sys.modules[__name__])
        self.space = SpaceEditor(self, sys.modules[__name__])
        self.record_ids = RecordIds(self, sys.modules[__name__])
        from talk_segments import SegmentService
        self.talk_segments = SegmentService(self, sys.modules[__name__])
        from original_dialogue import OriginalDialogue
        self.original_dialogue = OriginalDialogue(lambda: self.game)
        if self.project_preferences.saved.get('cleanupPending'):
            self.project_preferences.apply(self.project_preferences.saved, self.project_preferences.ignored)

    def close(self):
        # Release OS handles (read-only SQLite locks the file on Windows) so
        # switching games or shutting down never leaves files undeletable.
        holder = getattr(self, 'original_dialogue', None)
        if holder is not None:
            try: holder.close()
            except Exception: pass

    def _project_root(self, path, readonly):
        if readonly:
            return self.workshop if path.parent == self.workshop else None
        if is_workshop_path(path, self.workshop): return None
        if path in self.extra_mods: return path
        return self.mods if path.parent == self.mods else None

    def _load_project_paths(self):
        # This is an optional, disposable index of paths and manifest metadata only.
        try:
            if self._project_index_path.stat().st_size > 8 * 1024 * 1024: return
            data = read_json(self._project_index_path, {})
            if data.get('version') != 1 or data.get('roots') != self._project_index_roots: return
            for row in data.get('entries', [])[:10000]:
                if not isinstance(row, dict) or not isinstance(row.get('path'), str) or type(row.get('readonly')) is not bool: continue
                path, readonly = Path(row['path']), row['readonly']
                if not path.is_absolute() or self._project_root(path, readonly) is None or self.project_preferences.blocked(path): continue
                if not isinstance(row.get('name'), str) or not isinstance(row.get('package'), str): continue
                ident = ('workshop:' if readonly else 'local:') + hashlib.sha256(str(path).encode()).hexdigest()[:24]
                self._project_paths[ident] = Project(ident, path, readonly, row['name'], row['package'])
                self._project_metadata[str(path)] = row
        except (OSError, ApiError, ValueError, TypeError, AttributeError):
            self._project_paths.clear(); self._project_metadata.clear()

    def _project_at(self, root, path, readonly):
        if root is None or self.project_preferences.blocked(path) or self.backups.excluded(path): return None
        if not path.is_dir() or path.name.startswith('.') or path.is_symlink() or (hasattr(path, 'is_junction') and path.is_junction()) or not inside(path, root): return None
        manifest_path = path / 'manifest.json'
        if not manifest_path.is_file() and not (path / 'Cfgs/zh-cn').is_dir(): return None
        if not inside(manifest_path, path): return None
        try: version = list(file_fingerprint(manifest_path))
        except FileNotFoundError: version = None
        cached = self._project_metadata.get(str(path))
        if cached and cached.get('stamp') == version:
            name, package = cached['name'], cached['package']
        else:
            try: manifest = read_json(manifest_path, {})
            except (ApiError, OSError): manifest = {}
            if not isinstance(manifest, dict): manifest = {}
            metadata = manifest.get('metadata') or {}
            if not isinstance(metadata, dict): metadata = {}
            name, package = display_name(manifest.get('title'), path.name), str(metadata.get('packageId') or path.name)
            self._project_metadata[str(path)] = {'path': str(path), 'readonly': readonly, 'stamp': version, 'name': name, 'package': package}
        ident = ('workshop:' if readonly else 'local:') + hashlib.sha256(str(path).encode()).hexdigest()[:24]
        project = Project(ident, path, readonly, name, package)
        self._project_paths[ident] = project
        return project

    def projects(self):
        with self.lock:
            result, candidates = [], []
            if not is_workshop_path(self.mods, self.workshop):
                try: candidates.extend((self.mods, path, False) for path in sorted(self.mods.iterdir(), key=lambda p: p.name.casefold()))
                except OSError: pass
            candidates.extend((path, path, False) for path in self.extra_mods if not is_workshop_path(path, self.workshop))
            try: candidates.extend((self.workshop, path, True) for path in sorted(self.workshop.iterdir(), key=lambda p: p.name.casefold()))
            except OSError: pass
            seen = set()
            for root, path, readonly in candidates:
                try: resolved = path.resolve()
                except OSError: continue
                if not resolved.exists() or resolved.name == 'StudentAgeStudioRemovedMods' or 'StudentAgeStudioRemovedMods' in resolved.parts: continue
                identity = os.path.normcase(str(resolved))
                if identity in seen: continue
                seen.add(identity)
                try: project = self._project_at(root, path, readonly)
                except OSError: project = None
                if project: result.append(project)
            self._project_paths = {p.id: p for p in result}
            self._project_metadata = {str(p.path): self._project_metadata[str(p.path)] for p in result}
            data = {'version': 1, 'roots': self._project_index_roots, 'entries': list(self._project_metadata.values())[:10000]}
            encoded = json_bytes(data)
            digest = hashlib.sha256(encoded).hexdigest()
            if digest != self._project_index_saved:
                try:
                    atomic_write(self._project_index_path, encoded)
                    self._project_index_saved = digest
                except OSError: pass
            return result

    def project_list(self):
        return self.projects()

    def preserve_editing_rows(self, project, name, rows):
        return original_mode.preserve_rows(self, project, name, rows)

    def editing_rows(self, project, name):
        import original_mode
        rows = read_json(safe_path(project.path, 'Cfgs/zh-cn/'+name+'.json'), {})
        if project.original_mode: validate_map(rows, name, allow_zero=True)
        return original_mode.visible_rows(self, project, name, rows, dialogue=True)

    def project(self, project_id, writable=False):
        if not isinstance(project_id, str) or not project_id.startswith(('local:', 'workshop:')):
            raise ApiError('模组编号无效，请刷新列表。', 404, 'not_found')
        if project_id in self.project_preferences.ignored:
            raise ApiError("此订阅模组已设为不读取，可在工坊设置中重新启用。", 404, "ignored_project")
        with self.lock:
            known = self._project_paths.get(project_id)
            if known:
                try: project = self._project_at(self._project_root(known.path, known.readonly), known.path, known.readonly)
                except OSError: project = None
                if project is None:
                    self._project_paths.pop(project_id, None)
                    self._project_metadata.pop(str(known.path), None)
            else: project = next((p for p in self.projects() if p.id == project_id), None)
            if project:
                if writable and project.readonly:
                    raise ApiError('订阅模组只能浏览；请复制为本地副本后编辑。', 403, 'read_only')
                return original_mode.view_project(project)
        raise ApiError('未找到该模组，请刷新列表或检查模组文件夹。', 404, 'not_found')

    def cfg_files(self, project):
        folder = safe_path(project.path, "Cfgs/zh-cn")
        if not folder.exists():
            return {}
        result = {}
        # safe_path resolved the folder inside the mod, so a file in it that is not a link is inside as well.
        # Resolving every file again cost tens of thousands of disk lookups per scan across all mods, which
        # stalled the editor while the game cache was being written.
        for path in sorted(folder.glob("*.json")):
            if path.is_symlink():
                raise ApiError("配置中存在越界文件链接，请先移除。", 403)
            result[path.name] = path
        return result

    def cfg_table_files(self, project):
        # Field-label dictionaries are auxiliary documents, not numbered game rows.
        # Keep them in cfg_files for revision checks, raw JSON access and copying.
        # Do not infer this exemption from invalid contents: damaged Cfg tables
        # must still block destructive reference rewrites.
        auxiliary = {'customkeymap.json'}
        return {name: path for name, path in self.cfg_files(project).items()
                if name.casefold() not in auxiliary}

    def readable_maps(self, project, selected=None):
        maps, failures = {}, {}
        for name, path in self.cfg_table_files(project).items():
            if selected is not None and name not in selected: continue
            try:
                rows = read_json(path, {})
                # This path validates table keys without rewriting native IDs:
                # repair/cascade still needs the original rows, including mismatches.
                if not isinstance(rows, dict):
                    raise ApiError(name + " 必须是以编号为键的配置表。")
                for key, row in rows.items():
                    if (not valid_id(key) and key != "0") or not isinstance(row, dict) or (
                            key == "0" and (row.get("id") != 0 or isinstance(row.get("id"), bool))):
                        raise ApiError(name + " 中的编号必须为正整数，并与该条内容自身的编号一致。")
                maps[name] = rows
            except ApiError as error: failures[name] = error
        return maps, failures

    @contextmanager
    def catalog_scope(self):
        """Share one original catalogue within a read operation; revisions stay live."""
        if hasattr(self._read_context, 'catalog'):
            yield
            return
        self._read_context.catalog = self.catalog()
        try:
            yield
        finally:
            del self._read_context.catalog

    def catalog_paths(self):
        root = game_cache(self.game)
        return root, [root / "game-catalog.json", root / "asset-map.json", root / "audio-map.json"]

    def table_stamp(self):
        """Changes when the original tables change. Extracted pictures and sounds do not count."""
        root, paths = self.catalog_paths()
        return tuple((str(path), path.stat().st_mtime_ns, path.stat().st_size) for path in paths[:1]
                     if path.is_file() and inside(path, root))

    def catalog_stamp(self):
        root, paths = self.catalog_paths()
        return tuple((str(path), path.stat().st_mtime_ns, path.stat().st_size) for path in paths
                     if path.is_file() and inside(path, root))

    def catalog_prepared(self):
        """Whether the original game tables were extracted, without loading the catalog.

        extract_catalog writes game-catalog.json atomically from catalog-schema.json,
        so the file's presence answers the same question as catalog()['schemas'].
        """
        if self._catalog_stamp is not None and self.catalog_stamp() == self._catalog_stamp:
            from original_dialogue import path as dialogue_path
            return bool(self._catalog_cache.get('schemas')) and dialogue_path(self.game).is_file()
        root, paths = self.catalog_paths()
        try:
            from original_dialogue import path as dialogue_path
            return (paths[0].is_file() and inside(paths[0], root) and paths[0].stat().st_size > 0
                    and dialogue_path(self.game).is_file())
        except OSError:
            return False

    def _cfg_bundles(self):
        return {p.name: p.stat().st_size for folder in (self.game / 'StudentAge_Data/StreamingAssets', self.game / 'DLC') for p in folder.rglob('*cfgs*.bundle')}

    def catalog_outdated(self):
        """Whether the game has other tables by now than the ones that were read: it has been updated, or an add-on has come or gone.
        False when the game is not there or nobody can tell, and after an attempt to read exactly these has failed."""
        try:
            with self.catalog_paths()[1][0].open('rb') as file:
                file.seek(max(0, file.seek(0, 2) - 8192))
                end = file.read().decode('utf-8', 'ignore')
            there = every = self._cfg_bundles()
        except OSError:
            return False
        known = re.search(r'"cfgBundles": (\{[^{}]*\})\}\s*$', end)
        if known:
            known = json.loads(known[1])
        elif known := re.search(r'"sourceBundles": (\[[^\[\]]*\])\}\s*$', end):  # read by an older version, which wrote down the names of the Chinese ones
            known, there = sorted(json.loads(known[1])), sorted(name for name in every if 'cfgs-' not in name.lower())
        return known is not None and bool(there) and known != there and every != self._catalog_tried

    def catalog(self):
        if hasattr(self._read_context, 'catalog'):
            return self._read_context.catalog
        with self._catalog_lock:
            return self._load_catalog()

    def _load_catalog(self):
        root, paths = self.catalog_paths()
        stamp = self.catalog_stamp()
        if stamp == self._catalog_stamp:
            return self._catalog_cache
        # Release the previous copy before parsing the new one.
        self._catalog_stamp, self._catalog_cache = None, {}
        merged = {}
        deferred_maps = []
        for path in paths:
            if not path.is_file() or not inside(path, root):
                continue
            # Read the canonical table catalog first. Asset and audio maps are
            # independent lazy groups; opening event text does not parse either.
            def read_generated(path=path):
                from catalog_reader import read_catalog
                try:
                    data = read_catalog(path)
                except (OSError, ValueError, UnicodeError, RecursionError):
                    return {}
                return data if isinstance(data, dict) else {}
            if path.name in ('asset-map.json', 'audio-map.json'):
                names = ('assetMap', 'bundles', 'bundleOutputs', 'failures') if path.name == 'asset-map.json' else ('audioMap', 'audioMetadata', 'audioBundles', 'audioFailures')
                expected = (path.stat().st_mtime_ns, path.stat().st_size)
                def deferred(path=path, names=names, expected=expected, read_generated=read_generated):
                    if (path.stat().st_mtime_ns, path.stat().st_size) != expected:
                        raise ApiError('素材索引已更新，请重试读取；当前草稿不受影响。', 409, 'conflict')
                    data = read_generated()
                    return {key: data[key] for key in names if key in data}
                deferred_maps.append((names, deferred))
                continue
            source_stamp = (str(path), path.stat().st_mtime_ns, path.stat().st_size)
            if self._core_catalog_source and self._core_catalog_source[0] == source_stamp:
                data = self._core_catalog_source[1]
            else:
                data = read_generated()
                self._core_catalog_source = (source_stamp, data)
            for key, value in data.items():
                if isinstance(value, dict) and isinstance(merged.get(key), dict):
                    merged[key].update(value)
                elif key == 'baseTalkIds' and isinstance(value, list):
                    merged[key] = list(dict.fromkeys((merged.get(key) or []) + value))
                else:
                    merged[key] = value
        if merged.get("schemas"):  # read from the game some time ago: this version may know a field better
            merged["schemas"] = {**merged["schemas"], **gameplay_features.PACKED}
        if "PaperCfg" not in merged.get("tables", {}):
            from paper_ui import base_papers
            merged.setdefault("tables", {})["PaperCfg"] = base_papers(self.game)
        if 'GiftEvtCfg' not in merged.get('tables', {}):
            from paper_ui import base_papers
            merged.setdefault('tables', {})['GiftEvtCfg'] = base_papers(self.game, 'GiftEvtCfg')
        # The compact story endpoint keeps local dialogue/event scope. Generic table endpoints expose all base rows.
        for name in ("persons", "faces", "backgrounds", "cgs", "papers", "giftEvents"):
            if name not in merged and isinstance(merged.get("tables"), dict):
                merged[name] = merged["tables"].get(TABLES[name][:-5], {})
        from catalog_reader import DeferredCatalog
        result = DeferredCatalog(merged, deferred_maps, self._catalog_lock)
        self._catalog_stamp, self._catalog_cache = stamp, result
        return result

    def catalog_rows(self, table, catalog=None):
        catalog = self.catalog() if catalog is None else catalog
        tables = catalog.get("tables", {})
        if isinstance(tables, dict):
            rows = tables.get(table, tables.get(table + ".json"))
            if isinstance(rows, dict):
                return rows
        if table in (*gameplay_features.NAMES, *gameplay_features.LOOKUPS, *gameplay_features.EXTRA):
            return gameplay_features.original_rows(self.game, table)
        alias = next((key for key, filename in TABLES.items() if filename == table + ".json"), None)
        rows = catalog.get(alias, {}) if alias else {}
        return rows if isinstance(rows, dict) else {}

    def native_rounds(self):
        """{event of the original: the first round in which it can come}. The school stage of a preview goes by it: firstRound in app.js."""
        native, stamp = self.catalog_rows('EvtCfg'), self.table_stamp()
        if self._native_rounds[0] != stamp:
            import craft
            self._native_rounds = stamp, craft.first_rounds(native)
        return self._native_rounds[1]

    def api_romance(self, project):
        data = read_json(safe_path(project.path,'StudentAgeStudio/character-romance.json'), {})
        if not isinstance(data, dict): raise ApiError('恋爱配置文件格式无效，原文件已保留。')
        return data

    def revision_paths(self, project):
        paths = [path for relative,path in self.json_document_files(project).items() if relative != 'manifest.json']
        paths += [project.path / "manifest.json", project.path / "StudentAgeStudio/deleted-talks.json",
                  project.path / "StudentAgeStudio/editor-state.json", project.path / "StudentAgeStudio/audio-cues.json",
                  project.path / "StudentAgeStudio/original-edits.json", project.path / "StudentAgeStudio/social-state.json", project.path / "StudentAgeStudio/switch-names.json", project.path / "StudentAgeStudio/event-folders.json", project.path / "StudentAgeStudio/event-notes.json", project.path / "StudentAgeStudio/outlines.json", project.path / "StudentAgeStudio/character-outfits.json", project.path / "StudentAgeStudio/character-romance.json", project.path / "StudentAgeStudio/space-layouts.json", project.path / "StudentAgeStudio/plugins.json", project.path / "EC2BUnofficialPatch/CustomMinigamecfg.json"]
        audio_config = project.path / 'BetterAudio/BetterAudio.json'
        if audio_config.exists(): paths.append(audio_config)
        audio_imports = project.path / 'StudentAgeStudio/audio-imports.json'
        if audio_imports.exists(): paths.append(audio_imports)
        for relative in ('ScreenVideo/CustomVideo.json', 'EC2BUnofficialPatch/ScreenVideo/CustomVideo.json'):
            config = project.path / relative
            if config.exists(): paths.append(config)
        return paths

    # Folders whose JSON files count for the revision, besides everything below Cfgs.
    REVISION_FOLDERS = ('', 'StudentAgeStudio', 'BetterAudio', 'EC2BUnofficialPatch', 'ScreenVideo', 'EC2BUnofficialPatch/ScreenVideo')

    def _revision_listing(self, project):
        """Names, sizes and times of those files, from a handful of folder listings instead of a dozen questions per file."""
        base, out = str(project.path), []

        def take(entry):
            state = entry.stat(follow_symlinks=False)
            out.append((entry.path, state.st_size, state.st_mtime_ns, state.st_ctime_ns, state.st_ino))

        def walk(folder):
            with os.scandir(folder) as found:
                for entry in found:
                    if entry.is_symlink(): out.append((entry.path, -1, 0, 0, 0))
                    elif entry.is_dir(follow_symlinks=False): walk(entry.path)
                    elif entry.name.lower().endswith('.json'): take(entry)
        try: walk(os.path.join(base, 'Cfgs'))
        except FileNotFoundError: pass
        for name in self.REVISION_FOLDERS:
            try:
                with os.scandir(os.path.join(base, name) if name else base) as found:
                    for entry in found:
                        if entry.name.lower().endswith('.json') and entry.is_file(): take(entry)
            except (FileNotFoundError, NotADirectoryError): pass
        try:
            state = os.stat(game_cache(self.game) / 'game-catalog.json')
            out.append(('', state.st_size, state.st_mtime_ns, state.st_ctime_ns, state.st_ino))
        except FileNotFoundError: pass
        out.sort()
        return tuple(out)

    def revision(self, project, exact=False):
        """What the mod's configuration looks like now, as one token.

        Pages ask for it dozens of times. When the folder listings are the same as at the last full check, that
        check's answer still holds. Writing always checks in full. Windows listings do not show a change of the same
        size whose time was put back, so there the full check is also repeated every few seconds."""
        key = str(project.path)
        try: listing = self._revision_listing(project)
        except OSError: listing = None
        seen = self._revision_seen.get(key)
        if not exact and listing is not None and seen and seen[0] == listing and (os.name != 'nt' or time.monotonic() - seen[2] < 3):
            return seen[1]
        value = self._revision_checked(project)
        if listing is not None:
            if len(self._revision_seen) >= 64: self._revision_seen.pop(next(iter(self._revision_seen)), None)
            self._revision_seen[key] = (listing, value, time.monotonic())
        return value

    def _revision_checked(self, project):
        """Another program writing at this very moment is over in a few milliseconds: look again."""
        for wait in (.03, .1, .3, None):
            try:
                return self._revision_now(project)
            except ApiError as error:
                if wait is None or error.code != 'conflict': raise
                time.sleep(wait)

    def trail(self, reset=False):
        """[(project, revision before, revision after)] of what this request has written so far."""
        context = self.talk_segments.request_context
        if reset or not hasattr(context, 'trail'): context.trail = []
        return context.trail

    def _revision_now(self, project):
        # Revision tokens are opaque. Hash per-file digests so changing one JSON
        # never rereads unrelated files; fingerprints are still fresh on every call.
        with self.lock:
            paths = self.revision_paths(project)
            catalog_path = game_cache(self.game) / 'game-catalog.json'
            def fingerprint(path):
                try:
                    return file_fingerprint(path)
                except FileNotFoundError:
                    return None
            fingerprints = tuple((str(path), fingerprint(path)) for path in [*paths, catalog_path])
            key = str(project.path)
            cached = self._revision_cache.get(key)
            if cached and cached[0] == fingerprints:
                return cached[1]
            versions = dict(fingerprints)
            def content_digest(path):
                name = str(path); identity = versions[name]
                if identity is None: return b'<missing>'
                found = self._revision_file_digests.get(name)
                if found and found[0] == identity: return found[1]
                digest = hashlib.sha256()
                with path.open('rb') as stream:
                    for block in iter(lambda: stream.read(1024 * 1024), b''): digest.update(block)
                if fingerprint(path) != identity:
                    raise ApiError('检查时文件发生变化，请重试。', 409, 'conflict')
                value = digest.digest()
                self._revision_file_digests[name] = (identity, value)
                while len(self._revision_file_digests) > 8192: del self._revision_file_digests[next(iter(self._revision_file_digests))]
                return value
            digest = hashlib.sha256(b'StudentAgeStudio-revision-v2\0')
            project_root = project.path.resolve()
            for path in paths:
                digest.update(str(path.relative_to(project.path)).encode()); digest.update(b'\0')
                # Revision checks stream bytes, so an unrelated large table does
                # not need the JSON parser's size limit to save a smaller table.
                if versions[str(path)] is not None and not inside(path, project.path, project_root):
                    raise ApiError('配置文件路径无效。', 413)
                digest.update(content_digest(path)); digest.update(b'\0')
            if catalog_path.is_file() and inside(catalog_path, game_cache(self.game)) and catalog_path.stat().st_size <= MAX_JSON:
                digest.update(b'game-catalog.json\0'); digest.update(content_digest(catalog_path))

            revision = digest.hexdigest()
            if tuple((str(path), fingerprint(path)) for path in [*paths, catalog_path]) == fingerprints:
                if key not in self._revision_cache and len(self._revision_cache) >= 64:
                    self._revision_cache.pop(next(iter(self._revision_cache)))
                self._revision_cache[key] = (fingerprints, revision)
            else:
                raise ApiError('检查时模组发生变化，请重试。', 409, 'conflict')
            return revision

    def load(self, project_id, original_events=(), parsed=None):
        """parsed: tables the caller has just read from the very files of this revision."""
        with self.lock:
            project = self.project(project_id)
            revision = self.revision(project)
            catalog = self.catalog()
            result = {"project": project.public(), "revision": revision, "localIds": {},
                      "catalogAvailable": bool(catalog), "warnings": [], "unreadableTables": {}}
            local_talks = {}
            for name, filename in TABLES.items():
                try:
                    local = parsed[name] if parsed and name in parsed else read_json(safe_path(project.path, "Cfgs/zh-cn/" + filename), {})
                    local, mismatches = normalize_loaded_map(local, filename)
                    if name == 'talks': local_talks = local
                except ApiError as error:
                    if error.status not in (400, 422) or error.code != 'invalid_request': raise
                    local = {}
                    mismatches = 0
                    result['unreadableTables'][name] = error.message
                    result['warnings'].append(error.message + '。已保留原文件并跳过该表；其他正常内容仍可编辑。')
                if mismatches:
                    result["warnings"].append(filename + " 有 " + str(mismatches) + " 处行编号不一致，已在编辑副本中按表键修复；保存时会备份原文件。")
                inherited = self.catalog_rows(filename[:-5], catalog) if project.original_mode else catalog.get(name, {})
                if not isinstance(inherited, dict):
                    inherited = {}
                merged = clone(inherited)
                merged.update(local)
                if project.original_mode: merged = original_mode.visible_rows(self, project, filename[:-5], local, result["warnings"])
                result[name] = merged
                result["localIds"][name] = list(merged) if project.original_mode else list(local)
                catalog_ids = list(inherited)
                if not project.original_mode and isinstance(local, dict) and local:
                    # Local rows that replace an original record are reported so the editor can label the override.
                    if name == "events":
                        native = self.catalog_rows("EvtCfg", catalog)
                        catalog_ids += [key for key in local if key in native and key not in inherited]
                    elif name == "talks" and isinstance(catalog.get("baseTalkIds"), list):
                        base = {str(ident) for ident in catalog["baseTalkIds"]}
                        catalog_ids += [key for key in local if key in base and key not in inherited]
                result.setdefault("catalogIds", {})[name] = catalog_ids
            self.attach_original_dialogue(project, result, original_events)
            deleted = tombstones(read_json(safe_path(project.path, "StudentAgeStudio/deleted-talks.json"), {}), local_talks)
            result["deletedIds"] = [int(key) for key in deleted]
            result["replacements"] = deleted
            for key in deleted:
                result["talks"].pop(key, None)
            editor_state = read_json(safe_path(project.path, "StudentAgeStudio/editor-state.json"), {})
            order = editor_state.get("order", []) if isinstance(editor_state, dict) else []
            result["order"] = [int(ident) for ident in order if valid_id(ident) and str(ident) in result["talks"]]
            folders = editor_state.get("branchFolders", {}) if isinstance(editor_state, dict) else {}
            from branch_folders import reconcile_branch_folders, warning as branch_warning
            folders, dropped_folders = reconcile_branch_folders(result['talks'], folders)
            if dropped_folders: result['warnings'].append(branch_warning(dropped_folders))
            # A subsequent text/title save must also commit this pending sidecar
            # cleanup, rather than bypassing it through the content-only fast path.
            pending_folders = getattr(self, '_branch_folder_reconciliation', {})
            if dropped_folders:
                if len(pending_folders) >= 64 and project.id not in pending_folders: pending_folders.pop(next(iter(pending_folders)))
                pending_folders[project.id] = (revision, clone(folders), branch_warning(dropped_folders))
            else: pending_folders.pop(project.id, None)
            self._branch_folder_reconciliation = pending_folders
            import save_all
            result['saves'] = save_all.saves(editor_state) if isinstance(editor_state, dict) else []
            result["protagonistGender"] = 2 if isinstance(editor_state,dict) and editor_state.get("protagonistGender")==2 else 1
            grades=editor_state.get("eventGrades", {}) if isinstance(editor_state,dict) else {}
            result["eventGrades"]={str(k):v for k,v in grades.items() if type(v) is int and v in (0,1)} if isinstance(grades,dict) else {}
            result["branchFolders"] = clone(folders)
            from event_ownership import ownership
            previous_owners = editor_state.get('talkOwners', {})
            self.validate_talk_owners(previous_owners)
            result['talkOwners'] = ownership(result.get('events', {}), result.get('talks', {}), result.get('options', {}), folders, previous_owners)
            premises = editor_state.get("premises", {}) if isinstance(editor_state, dict) else {}
            if not isinstance(premises, dict):
                raise ApiError("剧情前提记录格式无效，请先恢复编辑记录备份。")
            result["premises"] = clone(premises)
            result["pinnedIds"] = self.clean_pinned(editor_state.get("pinnedIds") if isinstance(editor_state, dict) else None)
            result["goalImageIds"] = list(read_json(project.path/"StudentAgeStudio/goal-images.json", {}))
            result["audioCues"] = self.audio_cues(project, result["talks"])
            if revision != self.revision(project):
                raise ApiError("读取时模组发生了变化，请重新打开。", 409, "conflict")
            for path in [p for p in damaged_notes if project.path in Path(p).parents]:
                result["warnings"].append("编辑记录 " + Path(path).name + " 已损坏，已按空内容打开；剧情与配置不受影响。原文件保存在 StudentAgeStudio/Backups/damaged。")
            return result

    def restore_original_event(self, payload):
        """Explicit re-import revives only this original graph's deletion overrides."""
        with self.lock:
            project = self.project(payload.get('projectId'), writable=True)
            if payload.get('revision') != self.revision(project):
                raise ApiError('模组已变化，请保存后重新导入。', 409, 'conflict')
            ident = str(payload.get('eventId'))
            event = self.catalog_rows('EvtCfg').get(ident)
            if event is None:
                raise ApiError('原版事件未找到。', 404)
            if not self.original_dialogue.available():
                raise ApiError('原版对话数据库尚未就绪，请先读取游戏资源。', 409)
            talks, options = self.original_dialogue.reachable(event.get('talkId', []), event.get('options', []), set(), set())
            local_talks = read_json(project.path / 'Cfgs/zh-cn/TalkCfg.json', {})
            markers = tombstones(read_json(project.path / 'StudentAgeStudio/deleted-talks.json', {}), local_talks)
            local_options = read_json(project.path / 'Cfgs/zh-cn/OptionCfg.json', {})
            events = read_json(project.path / 'Cfgs/zh-cn/EvtCfg.json', {})
            events.setdefault(ident, {**clone(event), 'studioOverride': True})
            if not events[ident].get('talkId'):
                events[ident]['talkId'] = clone(event.get('talkId', []))
            # Existing edits win. Only deletion-generated rows are replaced by originals.
            restored = {key: row for key, row in talks.items() if key in markers or key not in local_talks or local_talks[key] == inert_talk(key, [])}
            return self.save({'projectId': project.id, 'revision': payload['revision'], 'events': events,
                              'talkPatch': {'version': 1, 'upsert': restored, 'deleted': []},
                              'options': {**options, **local_options}})

    def attach_original_dialogue(self, project, result, original_events=()):
        """Pull the original dialogue lines that this document's events reach.

        Normal mode: every event in the mod (a mod row overriding an original event keeps
        the original entry, so its lines come from the game). Original-resource mode: only
        events the user has edited or explicitly opened, so the whole game is never loaded.
        The rows are reported in catalogIds, never in localIds: unchanged, they are not saved.
        """
        store = self.original_dialogue
        if not store.available():
            return
        from original_dialogue import story_seeds
        events = result.get('events', {})
        if project.original_mode:
            try:
                owned = set(original_mode.owned(self, project).get('EvtCfg', []))
            except ApiError:
                owned = set()
            wanted = owned | {str(int(i)) for i in original_events if valid_id(i)}
            events = {key: row for key, row in events.items() if key in wanted}
            local_talks = set(original_mode.owned(self, project).get('TalkCfg', [])) if owned else set()
            local_options = set(original_mode.owned(self, project).get('OptionCfg', [])) if owned else set()
        else:
            local_talks, local_options = set(result['localIds'].get('talks', [])), set(result['localIds'].get('options', []))
        talk_seeds, option_seeds = story_seeds(events, result.get('talks', {}), result.get('options', {}), local_talks, local_options)
        if project.original_mode:
            # Rows already present (owned overrides) keep their content; everything else comes from the store.
            local_talks |= set(result.get('talks', {})); local_options |= set(result.get('options', {}))
        talks, options = store.reachable(talk_seeds, option_seeds, local_talks, local_options)
        if project.original_mode:
            # A mod row that overrides one of these original ids is the edit being shown, even if it
            # was written outside original-resource mode.
            for name, rows in (('TalkCfg', talks), ('OptionCfg', options)):
                try:
                    local = read_json(safe_path(project.path, 'Cfgs/zh-cn/' + name + '.json'), {})
                except ApiError:
                    continue
                if isinstance(local, dict):
                    for key in rows:
                        if isinstance(local.get(key), dict):
                            rows[key] = {**local[key], 'id': int(key)}
        for name, rows in (('talks', talks), ('options', options)):
            table = result.setdefault(name, {})
            added = [key for key in rows if key not in table]
            for key in added:
                table[key] = rows[key]
            ids = result.setdefault('catalogIds', {}).setdefault(name, [])
            # Set lookups: checking membership in the growing list was quadratic on large tables.
            known = set(ids)
            for key in added:
                if key not in known:
                    ids.append(key)
                    known.add(key)
            if project.original_mode:
                added_keys = set(added)
                result['localIds'][name] = [key for key in result['localIds'].get(name, []) if key not in added_keys] + added

    def other_premise_pairs(self, project):
        pairs = set()
        for other in self.projects():
            if other.id == project.id:
                continue
            try:
                state = read_json(safe_path(other.path, "StudentAgeStudio/editor-state.json"), {})
                pairs.update(premise_pairs(state.get("premises", {}) if isinstance(state, dict) else {}))
            except ApiError:
                pass
            try:
                files = self.cfg_table_files(other)
            except ApiError:
                continue
            for path in files.values():
                try:
                    pairs.update(premise_pairs(read_json(path, {})))
                except ApiError:
                    # Skip only the broken source; later valid tables still reserve their slots.
                    continue
        return pairs

    def normalize_premises(self, incoming, previous, all_maps, original_maps, catalog, project):
        if not isinstance(incoming, dict) or not isinstance(previous, dict) or len(incoming) > 20000:
            raise ApiError("剧情前提必须是有效的完整列表。")
        events = {**self.catalog_rows("EvtCfg", catalog), **all_maps.get("EvtCfg.json", {})}
        # Existing slots cannot move. Only newly allocated slots can collide
        # with other mods; normal text edits do not need to read every mod.
        occupied = (premise_pairs(original_maps) | premise_pairs(catalog) | self.other_premise_pairs(project)) if incoming.keys() - previous.keys() else set()
        names, pairs, result = set(), set(), {}
        for key, item in incoming.items():
            if not valid_id(key) or not isinstance(item, dict) or not valid_id(item.get("id")) or item.get("id") != int(key):
                raise ApiError("剧情前提的记录编号不一致。")
            old = previous.get(key, {})
            if not isinstance(old, dict):
                raise ApiError("已有剧情前提记录格式无效，请先恢复编辑记录备份。")
            row = {**clone(old), **clone(item)}
            talk = row.get("talkId")
            if talk is not None and (isinstance(talk, bool) or not isinstance(talk, int) or not valid_id(talk)):
                raise ApiError("剧情前提绑定的对话编号无效，请重新添加前提。")
            event, slot = row.get("eventId"), row.get("slot")
            if talk is not None:
                # A "talk reached" premise is pure editor data: eventId/slot are only a legacy identity, never storage.
                if not isinstance(event, int) or isinstance(event, bool) or event < 0: row["eventId"] = event = 0
                if not isinstance(slot, int) or isinstance(slot, bool) or slot < 0: row["slot"] = slot = int(key)
                pair = (event, slot)
            else:
                if not isinstance(event, int) or not valid_id(event) or event > 16777215 or not isinstance(slot, int) or isinstance(slot, bool) or not 0 <= slot <= 16777215:
                    raise ApiError("剧情前提的存储位置无效，请重新添加前提。")
                if str(event) not in events:
                    raise ApiError("剧情前提所属的剧情已不存在，请保留该剧情或先移除前提引用。")
                pair = (event, slot)
                if old and pair != (old.get("eventId"), old.get("slot")):
                    raise ApiError("已有前提只能修改名称，不能更换存储位置。")
                if pair in pairs or (not old and pair in occupied):
                    raise ApiError("前提存储位置已经被使用，请重新添加前提。", 409, "premise_conflict")
            name = row.get("name", "")
            if not isinstance(name, str) or len(name.strip()) > 120 or any(ord(c) < 32 for c in name):
                raise ApiError("前提名称最多 120 个字，不能包含换行。")
            name = name.strip() or "前提" + key
            if name in names and talk is None:
                raise ApiError("存在同名剧情前提，请更换名称或选择已有前提。")
            names.add(name)
            pairs.add(pair)
            row["name"] = name
            result[key] = row
        return result

    @staticmethod
    def clean_pinned(value):
        """IDs the author set by hand: never renumbered automatically."""
        result = {"talks": [], "options": [], "events": []}
        if isinstance(value, dict):
            for key in result:
                items = value.get(key)
                if isinstance(items, list):
                    result[key] = sorted({int(v) for v in items if valid_id(v)})[:100000]
        return result

    def premise_references(self, payload):
        project = self.project(payload.get('projectId'), writable=True)
        maps, failures = self.readable_maps(project)
        # Unreadable tables are skipped (and named) instead of blocking the check.
        for name, filename in TABLES.items():
            if name in payload: maps[filename] = validate_map(payload[name], filename, allow_zero=True)
        pair = (payload.get('eventId'), payload.get('slot'))
        talk = payload.get('talkId') if type(payload.get('talkId')) is int else None
        def referenced(value):
            if isinstance(value, list) and premise_command_pair(value) == pair and Number_code(value) == 111: return True
            if talk is not None and isinstance(value, list) and len(value) >= 3 and Number_code(value) == 3 and abs(Number_code(value[1:]) or 0) in (3, 30) and any(Number_code(value[i:]) == talk for i in (2, 3) if i < len(value)): return True
            children = value.values() if isinstance(value, dict) else value if isinstance(value, list) else []
            return any(referenced(child) for child in children)
        def Number_code(value):
            try: return int(float(value[0]))
            except (ValueError, TypeError, IndexError): return None
        refs = []
        for filename, rows in maps.items():
            for key, row in rows.items():
                if referenced(row): refs.append(str(row.get('title') or row.get('name') or row.get('content') or filename[:-5])[:80] + ' [' + str(key) + ']')
        for key,row in self.api_romance(project).items():
            if referenced(row): refs.append('人物表白前提 [' + str(key) + ']')
        result = {'references': list(dict.fromkeys(refs))}
        if failures: result['unreadable'] = [f'{name}（{error.message}）' for name, error in failures.items()]
        return result

    @property
    def export_root(self):
        return safe_path(self.game, "StudentAgeStudio/Exports")

    def export_text(self, payload):
        self.project(payload.get("projectId"))
        kind, content = payload.get("format", "txt"), payload.get("content")
        if kind not in {"txt", "md", "json"} or not isinstance(content, str) or not content.strip():
            raise ApiError("请选择导出格式和有效的对话内容。")
        if len(content.encode("utf-8")) > 64 * 1024 * 1024:
            raise ApiError("导出内容超过 64 MB，请缩小导出范围。", 413)
        if kind == "json":
            try:
                json.loads(content, parse_constant=lambda value: (_ for _ in ()).throw(ValueError(value)))
            except (ValueError, RecursionError):
                raise ApiError("导出的 JSON 内容格式不完整。")
        label = payload.get("filename") or "历史对话"
        if not isinstance(label, str):
            raise ApiError("导出文件名必须是文字。")
        label = re.sub(r'[\\/:<>"|?*\x00-\x1f]', "_", label).strip(" .")[:100] or "历史对话"
        if label.lower().endswith("." + kind):
            label = label[:-(len(kind) + 1)]
        name = label + "-" + time.strftime("%Y%m%d-%H%M%S") + "-" + secrets.token_hex(3) + "." + kind
        destination = safe_path(self.export_root, name)
        destination.parent.mkdir(parents=True, exist_ok=True)
        with destination.open("xb") as output:
            output.write(content.encode("utf-8-sig") if kind == "txt" else content.encode("utf-8"))
        return {"ok": True, "name": name, "path": str(destination), "url": "/api/exports?name=" + urllib.parse.quote(name)}

    def export_file(self, name):
        if not isinstance(name, str) or name != Path(name).name or Path(name).suffix not in {".txt", ".md", ".json"}:
            raise ApiError("导出文件名无效。")
        path = safe_path(self.export_root, name)
        if not path.is_file():
            raise ApiError("未找到导出的文件。", 404)
        return path

    def open_export(self, name):
        path = self.export_file(name)
        reveal_file(path)
        return {"ok": True, "path": str(path)}

    def _prune_commit_backups(self, project, keep=20, current=None):
        # Per-save snapshots under StudentAgeStudio/Backups/ would otherwise
        # grow without bound on autosave. Never fail the save for pruning.
        try:
            if not self.backups.settings().get('autoCleanup', True): return 0
            root = project.path / 'StudentAgeStudio/Backups'
            if not root.is_dir():
                return 0
            stamps = []
            for p in root.iterdir():
                if not p.is_dir() or p.is_symlink() or not re.fullmatch(r'\d{8}-\d{6}-[0-9a-f]{10}', p.name): continue
                try:
                    journal = json.loads((p / 'transaction.json').read_text(encoding='utf-8'))
                    if journal.get('state') == 'committed': stamps.append(p)
                except (OSError, ValueError, AttributeError): continue
            stamps.sort(key=lambda p: (p == current, (p / 'transaction.json').stat().st_mtime_ns, p.name))
            removed = 0
            for stale in stamps[:max(0, len(stamps) - keep)]:
                try:
                    shutil.rmtree(stale)
                    removed += 1
                except OSError:
                    continue
            return removed
        except OSError:
            return 0

    def commit(self, project, changes, expected_revision=None, *, allowed_record_ids=None, raw=False, _verified_text_only=False):

        """Serialize writers across independent desktop application instances."""
        save_review.checkpoint()
        lock_path = safe_path(project.path, "StudentAgeStudio/.save.lock")
        lock_path.parent.mkdir(parents=True, exist_ok=True)
        with lock_path.open("a+b") as lock_file:
            # Never wait forever for a peer that stopped responding: report it so the
            # editor can retry instead of hanging on saving with no way out.
            try:
                lock_file_acquire(lock_file)
            except BlockingIOError as error:
                raise ApiError("另一个窗口正在保存这个模组，暂时无法写入。请稍后重试。", 409, "save_busy") from error
            try:
                context = self.talk_segments.request_context
                generation = None
                if getattr(context, 'token', None):
                    candidate = self.talk_segments.generations.get(context.token)
                    if candidate and candidate.identity['path'] == str(project.path.resolve()):
                        generation = self.talk_segments.get(project.id, context.token)
                before = self.revision(project)
                # The window that asked for this write still holds the story as it is on disk: it stays in step.
                known = bool(generation) and generation.story_fingerprints == self.talk_segments.story_fingerprints(project)
                result = self._commit_unlocked(project, changes, expected_revision, allowed_record_ids=allowed_record_ids, raw=raw, _verified_text_only=_verified_text_only)
                revision = self.revision(project)
                self.trail().append((project.id, before, revision, [Path(name).stem for name in changes if name.startswith('Cfgs/')]))
                if generation:
                    if self.talk_segments.saved(project, generation.generation, revision, story_saved=known):
                        context.advanced = (generation.generation, revision, generation.write_epoch)
                return result
            finally:
                unlock_file(lock_file)

    def _commit_unlocked(self, project, changes, expected_revision=None, *, allowed_record_ids=None, raw=False, _verified_text_only=False):
        """Back up every changed file, stage all writes, replace atomically per file, and roll back errors.

        raw=True writes the user's own JSON text (raw source editor): the premise
        reconcile and record-ID checks need parsed tables and are skipped.
        Nothing here refuses a save except a stale revision; everything else becomes a note in commit_warnings.
        """
        self.commit_warnings = []
        if project.readonly:
            raise ApiError("创意工坊模组为只读。", 403)
        if expected_revision is not None and expected_revision != self.revision(project, exact=True):
            raise ApiError("模组已被游戏或另一个窗口修改，请重新载入后再保存。", 409, "conflict")
        if project.original_mode and not raw:
            changes = dict(changes)
            for relative, data in changes.items():
                match = re.fullmatch(r'Cfgs/zh-cn/([A-Za-z][A-Za-z0-9_]*Cfg)\.json', relative)
                if match:
                    rows = validate_map(json.loads(data), match[1], allow_zero=True)
                    changes[relative] = json_bytes(self.preserve_editing_rows(project, match[1], rows))
        # Premises are editor data (editor-state.json): saving never reads or rewrites other tables for them.
        if project.original_mode and not raw:
            import original_mode
            changes = original_mode.compact_changes(self, project, changes, sys.modules[__name__])
        if not raw and not _verified_text_only: self.commit_warnings.extend(self.record_ids.validate_created(project, changes, allowed_record_ids))
        normalized = {}
        for relative, data in changes.items():
            path = safe_path(project.path, relative)
            if path.exists():
                original_bytes = path.read_bytes()
                if original_bytes == data: continue
                if not raw and not _verified_text_only and relative.endswith('.json'):
                    original_value = read_json(path, {})  # Fail closed if this target is unreadable.
                    incoming_value = json.loads(data)
                    ordered_talks = relative == 'Cfgs/zh-cn/TalkCfg.json' and isinstance(original_value,dict) and isinstance(incoming_value,dict) and list(original_value) != list(incoming_value)
                    if same(original_value, incoming_value) and not ordered_talks: continue
            elif not raw and relative.startswith('Cfgs/zh-cn/') and json.loads(data) == {}:
                continue
            normalized[relative] = (path, data)
        if not normalized:
            return None
        step = getattr(self.watching, 'step', None)
        with step.write(project, {name: (path.read_bytes() if path.exists() else None, data) for name, (path, data) in normalized.items()}) if step else nullcontext():
            return self._write_files(project, normalized, expected_revision)

    def _write_files(self, project, normalized, expected_revision):
        stamp = time.strftime("%Y%m%d-%H%M%S") + "-" + secrets.token_hex(5)
        backup = safe_path(project.path, "StudentAgeStudio/Backups/" + stamp)
        backup.mkdir(parents=True, exist_ok=False)
        originals = {}
        stages = {}
        replaced = []
        try:
            for relative, (path, data) in normalized.items():
                originals[relative] = path.read_bytes() if path.exists() else None
                if originals[relative] is not None:
                    destination = safe_path(backup, relative)
                    destination.parent.mkdir(parents=True, exist_ok=True)
                    atomic_write(destination, originals[relative])
                path.parent.mkdir(parents=True, exist_ok=True)
                stage = path.with_name("." + path.name + "." + secrets.token_hex(6) + ".tmp")
                with stage.open("xb") as stream:
                    stream.write(data)
                    stream.flush()
                    os.fsync(stream.fileno())
                stages[relative] = stage
            journal = {"state": "prepared", "files": {key: value is not None for key, value in originals.items()}, "time": stamp}
            atomic_write(backup / "transaction.json", json_bytes(journal))
            if expected_revision is not None and expected_revision != self.revision(project, exact=True):
                raise ApiError("保存前模组发生了变化，请重新载入。", 409, "conflict")
            for relative, (path, _) in normalized.items():
                # Also catch changes made by external editors after the original snapshot.
                current = path.read_bytes() if path.exists() else None
                if current != originals[relative]:
                    raise ApiError("保存过程中检测到外部修改，已停止写入。", 409, "conflict")
                replace_file(stages[relative], path)
                replaced.append(relative)
            journal["state"] = "committed"
            atomic_write(backup / "transaction.json", json_bytes(journal))
            self._prune_commit_backups(project, current=backup)
            return str(backup)
        except Exception as failure:
            rollback_errors = []
            for relative in reversed(replaced):
                path = normalized[relative][0]
                try:
                    if originals[relative] is None:
                        path.unlink(missing_ok=True)
                    else:
                        # Same-volume snapshot rename can succeed even when the disk is full.
                        try: replace_file(safe_path(backup, relative), path)
                        except OSError:
                            fallback = path.with_name('.' + path.name + '.rollback-' + secrets.token_hex(6) + '.tmp')
                            try:
                                with fallback.open('xb') as stream: stream.write(originals[relative])
                                replace_file(fallback, path)
                            finally:
                                try: fallback.unlink(missing_ok=True)
                                except OSError: pass
                except OSError as error:
                    rollback_errors.append((relative, str(error)))
            try:
                atomic_write(backup / 'transaction.json', json_bytes({'state':'rollback_failed' if rollback_errors else 'rolled_back', 'files':list(originals),'errors':rollback_errors}))
            except OSError: pass
            if not rollback_errors: shutil.rmtree(backup, ignore_errors=True)  # nothing was changed, nothing to keep
            if rollback_errors:
                raise ApiError('保存失败，部分文件未能恢复：' + '、'.join(name for name,_ in rollback_errors) + '。请保留并恢复磁盘快照：' + str(backup), 500, 'rollback_failed') from failure
            raise

        finally:
            for stage in stages.values():
                try: stage.unlink(missing_ok=True)
                except OSError: pass

    def folder_natives(self, folders):
        """Original lines and options that folders speak of. They are in a store of their own, not among the tables of the catalogue."""
        talks, options = set(), set()
        for folder in folders.values() if isinstance(folders, dict) else ():
            if isinstance(folder, dict):
                goes_on = folder.get('continuation') if isinstance(folder.get('continuation'), dict) else {}
                talks.update(str(i) for value in (folder.get('parentTalkId'), folder.get('routerId'), folder.get('exitId'), folder.get('endId'), goes_on.get('talkId')) for i in [value] if valid_id(i))
                talks.update(str(i) for value in (folder.get('talkIds'), folder.get('baseNext'), folder.get('failureNext'), goes_on.get('targets')) if isinstance(value, list) for i in value if valid_id(i))
                options.update(str(i) for i in [folder.get('optionId')] if valid_id(i))
        return {'TalkCfg': self.original_dialogue.rows('TalkCfg', sorted(talks)), 'OptionCfg': self.original_dialogue.rows('OptionCfg', sorted(options))}

    def normalize_branch_folders(self, incoming, previous, all_maps, original_maps, catalog, redirects, removed_options):
        """Validate editor ownership only; runtime edges remain exclusively in the submitted Cfg rows."""
        if not isinstance(incoming, dict) or not isinstance(previous, dict):
            raise ApiError("对话夹记录必须是完整的对象。")
        if len(incoming) > 20000:
            raise ApiError("对话夹数量过多。", 413)
        if not incoming:
            return {}

        def preserve_unknown(old, new):
            result = clone(old) if isinstance(old, dict) else {}
            for key, value in new.items():
                result[key] = preserve_unknown(result.get(key), value) if isinstance(value, dict) else clone(value)
            return result

        natives = self.folder_natives(incoming)

        def merged(table, maps):
            return {**self.catalog_rows(table, catalog), **natives.get(table, {}), **maps.get(table + ".json", {})}

        talks = merged("TalkCfg", all_maps)
        old_talks = merged("TalkCfg", original_maps)
        options = merged("OptionCfg", all_maps)
        events = merged("EvtCfg", all_maps)
        known_talks = set(talks)
        known_talks.update(str(ident) for ident in catalog.get("baseTalkIds", []) if valid_id(ident))
        known_talks.difference_update(redirects)
        normalized, owners = {}, {}
        for key, incoming_folder in incoming.items():
            old = previous.get(key, {})
            if not isinstance(incoming_folder, dict):
                raise ApiError("每个对话夹都需要有效的归属记录。")
            folder = preserve_unknown(old, incoming_folder)
            parent, option = folder.get("parentTalkId"), folder.get("optionId")
            conditional = folder.get("kind") == "condition"
            if conditional:
                branch = folder.get("branchId")
                if not valid_id(parent) or not valid_id(branch) or key != f"{parent}:branch:{branch}":
                    raise ApiError("条件分支的父对话与名称不一致。")
                parent = int(parent)
                if str(parent) in redirects:
                    continue
                if str(parent) not in talks:
                    raise ApiError("条件分支的父对话不存在。")
                for field in ("routerId", "exitId", "endId"):
                    ident = folder.get(field)
                    node = talks.get(str(ident))
                    if not valid_id(ident) or not node or ident == parent:
                        raise ApiError("条件分支的连接记录不完整。")
                    if str(node.get("content") or "").strip() or node.get("roles") or node.get("option") or node.get("effect") or node.get("screenEffect"):
                        raise ApiError("分支连接记录不能包含台词、选项或演出效果。")
                base = folder.get("baseNext")
                if not isinstance(base, list) or any((x != 0 and not valid_id(x)) or (x != 0 and str(x) not in known_talks) for x in base):
                    raise ApiError("条件分支的后续对话无效。")
            else:
                if not valid_id(parent) or not valid_id(option) or key != str(parent) + ":" + str(option):
                    raise ApiError("对话夹的父对话、选项与记录名称不一致。")
                parent, option = int(parent), int(option)
                if str(parent) in redirects or str(option) in removed_options:
                    continue
                parent_row = talks.get(str(parent))
                old_parent = old_talks.get(str(parent), {})
                # Stale folders (their parent talk or option was renamed or removed, e.g. through
                # the JSON editor) carry nothing the talks themselves do not: drop them quietly.
                if parent_row is not None and option not in (parent_row.get("option") or []):
                    continue
                if parent_row is None:
                    if str(parent) not in known_talks or not isinstance(old, dict) or old.get("parentTalkId") != parent or old.get("optionId") != option:
                        continue
                if str(option) not in options:
                    continue
            if conditional and folder.get("failureNext") is not None:
                failure = folder["failureNext"]
                if not isinstance(failure, list) or any(not valid_id(ident) for ident in failure):
                    raise ApiError("分支失败去向必须是有效的对话。")
                failure = [new for ident in failure for new in redirects.get(str(ident), [ident])]
                if any(str(ident) not in known_talks for ident in failure):
                    raise ApiError("分支失败去向不存在。")
                folder["failureNext"] = failure
            members = folder.get("talkIds")
            if not isinstance(members, list) or any(not valid_id(ident) for ident in members):
                raise ApiError("对话夹内容必须是有序的对话列表。")
            members = [int(ident) for ident in members if str(ident) not in redirects]
            if len(members) != len(set(members)):
                raise ApiError("同一句对话不能在对话夹中重复出现。")
            for ident in members:
                if str(ident) not in known_talks:
                    raise ApiError("对话夹引用了不存在的对话。")
                if ident in owners:
                    raise ApiError("同一句对话不能同时属于两个对话夹。")
                owners[ident] = parent
            continuation = folder.get("continuation", {"kind": "end"})
            if not isinstance(continuation, dict):
                raise ApiError("对话夹后续设置格式无效。")
            kind = continuation.get("kind")
            if kind == "talk":
                target = continuation.get("talkId")
                if not valid_id(target):
                    raise ApiError("请选择有效的后续对话。")
                if str(target) in redirects:
                    replacements = redirects[str(target)]
                    if len(replacements) == 1:
                        continuation["talkId"] = target = replacements[0]
                    else:
                        continuation["kind"] = "end"
                        continuation.pop("talkId", None)
                        kind = "end"
                if kind == "talk" and str(target) not in known_talks:
                    raise ApiError("对话夹的后续对话不存在。")
            elif kind == "event":
                target = continuation.get("eventId")
                if not valid_id(target) or str(target) not in events:
                    raise ApiError("对话夹的后续剧情不存在。")
            elif kind == "targets" and conditional:
                if not isinstance(continuation.get("targets"), list) or any((x != 0 and not valid_id(x)) or (x != 0 and str(x) not in known_talks) for x in continuation["targets"]):
                    raise ApiError("原有分支出口无效。")
            elif kind == "following" and conditional:
                pass
            elif kind != "end":
                old_continuation = old.get("continuation") if isinstance(old, dict) else None
                if not isinstance(old_continuation, dict) or continuation != old_continuation:
                    raise ApiError("尚不支持这种对话夹后续设置。")
            folder.update(parentTalkId=parent, talkIds=members, continuation=continuation)
            if not conditional:
                folder["optionId"] = option
            normalized[key] = folder
        internal_owners = {}
        for key, folder in normalized.items():
            if folder.get("kind") != "condition":
                continue
            for field in ("routerId", "exitId", "endId"):
                ident = folder[field]
                identity = (folder["parentTalkId"], "end") if field == "endId" else (key, field)
                if ident in owners or (ident in internal_owners and internal_owners[ident] != identity):
                    raise ApiError("分支连接记录不能被其他对话夹占用。")
                internal_owners[ident] = identity
        # Parent dialogues can themselves live in another folder, but ownership must form a forest.
        finished = set()
        for member in owners:
            current, chain = member, set()
            while current in owners and current not in finished:
                if current in chain:
                    raise ApiError("对话夹不能包含其所属的对话，也不能循环归属。")
                chain.add(current)
                current = owners[current]
            finished.update(chain)
        return normalized

    def validate_talk_owners(self, value):
        if not isinstance(value, dict) or any(not valid_id(t) or not isinstance(owners, list) or any(not valid_id(e) for e in owners) for t,owners in value.items()):
            raise ApiError('对话所属事件记录格式无效，请恢复编辑记录备份。')

    def native_story_rows(self, payload):
        """Which of these lines and options exist in the original game, so that restoring an event restores them too."""
        self.project(payload.get('projectId'))
        out = {}
        for key, table in (('talks', 'TalkCfg'), ('options', 'OptionCfg')):
            asked = [str(i) for i in payload.get(key) or [] if valid_id(i)][:20000]
            known = {**{i: 1 for i in asked if i in self.catalog_rows(table)}, **self.original_dialogue.rows(table, asked)}
            out[key] = [int(i) for i in asked if i in known]  # also those the mod has never changed: taken for lines of the author, they would be deleted from the game
        return out

    def renumber_rows(self, payload):
        """Rewrite the given rows for a client-computed TalkCfg/OptionCfg renumbering.

        The editor keeps its own copy of the mod; only rows that reference the
        renumbered IDs are sent. References inside effects, conditions and
        typed fields follow the same rules as manual ID changes."""
        with self.lock:
            project = self.project(payload.get("projectId"), writable=True)
            if project.original_mode:
                raise ApiError("原版资源修改模式不整理对话编号。")
            catalog = self.catalog()
            mappings = {}; conflicts = {}
            for table, mapping in (payload.get("mappings") or {}).items():
                if table not in ("TalkCfg", "OptionCfg", "EvtCfg") or not isinstance(mapping, dict):
                    raise ApiError("编号映射格式无效。")
                clean = {}
                for before, after in mapping.items():
                    if not valid_id(before) or not valid_id(after):
                        raise ApiError("编号映射格式无效。")
                    clean[str(int(before))] = int(after)
                if len(set(clean.values())) != len(clean):
                    raise ApiError("编号映射存在重复的新编号。")
                base = set(self.catalog_rows(table, catalog))
                if table == "TalkCfg" and isinstance(catalog.get("baseTalkIds"), list):
                    base.update(str(ident) for ident in catalog["baseTalkIds"] if valid_id(ident))
                # A mod row may take an original row's ID (it overrides that row in the game); the editor
                # shows the conflict beside the record instead of refusing the change.
                collisions = sorted(v for v in clean.values() if str(v) in base and str(v) not in clean)
                if collisions: conflicts[table] = collisions
                if clean: mappings[table] = clean
            tables = {}
            for name, rows in (payload.get("tables") or {}).items():
                table = self.table_name(name)
                if not isinstance(rows, dict) or any(not valid_id(k) or not isinstance(v, dict) for k, v in rows.items()):
                    raise ApiError(table + " 的行格式无效。")
                revised = self.record_ids.rewrite(table, rows, mappings) if mappings else clone(rows)
                if table in mappings:
                    mapping = mappings[table]
                    revised = {str(mapping.get(key, int(key))): {**row, "id": mapping.get(key, int(key))} for key, row in revised.items()}
                tables[table] = revised
            loose = [[name, self.record_ids.rewrite(self.table_name(name), {'0': row}, mappings)['0'] if mappings and isinstance(row, dict) else row] for name, row in payload.get('loose') or []]
            return {"tables": tables, "mappings": mappings, "conflicts": conflicts, "loose": loose}

    def story_save_maps(self, project, payload):
        """Ordinary edits need story dependencies, not every unrelated mod table.

        Deletion, ID migration and premise-writer changes retain the full reference pass.
        This selects JSON contents only; revision checks still inspect every file.
        """
        if project.original_mode or payload.get('idMappings') or payload.get('deletedIds') or payload.get('replacements') or payload.get('_fullCatalogTable'):
            return self.readable_maps(project)
        state = read_json(safe_path(project.path, 'StudentAgeStudio/editor-state.json'), {})
        if not isinstance(state, dict) or state.get('deletedPremisePairs') or ('premises' in payload and payload['premises'] != state.get('premises', {})) or read_json(safe_path(project.path, 'StudentAgeStudio/deleted-talks.json'), {}):
            return self.readable_maps(project)
        selected = {'TalkCfg.json', 'OptionCfg.json', 'EvtCfg.json', 'AudioCfg.json'}
        selected.update(filename for name, filename in TABLES.items() if name in payload)
        if 'events' in payload:
            selected.update({'MapCfg.json', 'EvtTypeCfg.json'})
            event_rows = payload['events'] if isinstance(payload['events'], dict) else {}
            groups = state.get('externalDialogueFolders', {})
            if any(isinstance(row, dict) and row.get('studioGiftBindings') for row in event_rows.values()) or (
                    isinstance(groups, dict) and any(isinstance(folder, dict) and folder.get('giftEventId') for folder in groups.values())):
                selected.add('GiftEvtCfg.json')
        if 'externalDialogueFolders' in payload:
            from external_usages import KINDS
            for groups in (state.get('externalDialogueFolders', {}), payload['externalDialogueFolders']):
                if not isinstance(groups, dict): continue
                for folder in groups.values():
                    if not isinstance(folder, dict): continue
                    for use in (folder.get('uses', []) if isinstance(folder.get('uses', []), list) else []):
                        definition = KINDS.get(use.get('kind')) if isinstance(use, dict) else None
                        if definition: selected.add(definition['table'] + '.json')
        maps, unreadable = self.readable_maps(project, selected)
        patch = payload.get('talkPatch')
        if patch and (not isinstance(patch, dict) or patch.get('deleted')):
            return self.readable_maps(project)
        for name, filename in TABLES.items():
            rows = payload.get(name)
            partial = name == 'talks' and isinstance(patch, dict)
            if partial: rows = patch.get('upsert')
            if rows is None: continue
            old = maps.get(filename, {})
            if not isinstance(rows, dict) or not partial and set(old) - set(rows):
                return self.readable_maps(project)
            if any(not isinstance(row, dict) or type(row.get('id')) is not int or str(row['id']) != str(key)
                   for key, row in rows.items()):
                # Native-id repair can delete an old key and cascade into tables
                # beyond the ordinary story dependencies.
                return self.readable_maps(project)
            if state.get('premises'):
                for key, row in rows.items():
                    if premise_writers(row) != premise_writers(old.get(key, {})):
                        return self.readable_maps(project)
        return maps, unreadable

    def _simple_story_snapshot(self, project, payload, maps, state):
        """Use row sharing only where later normalizers cannot mutate old rows."""
        allowed = {'projectId', 'revision', 'talkGeneration', 'talks', 'talkPatch', 'options', 'events',
                   'talkOwners', 'branchFolders', 'premises', 'pinnedIds', 'order', 'protagonistGender',
                   'eventGrades', 'deletedIds', '_confirmedSaveWarnings'}
        if project.original_mode or set(payload) - allowed or payload.get('deletedIds'):
            return False
        if not isinstance(state, dict) or state.get('premises') or state.get('deletedPremisePairs') or payload.get('premises'):
            return False
        for field, table in (('events', 'EvtCfg.json'), ('options', 'OptionCfg.json'), ('talks', 'TalkCfg.json')):
            if field in payload and (not isinstance(payload[field], dict) or maps.get(table, {}).keys() - payload[field].keys()):
                return False
            # repair_map may move a row to its native id, removing the old key.
            # That activates deletion cascades, whose original snapshot is deep.
            if field in payload and any(not isinstance(row, dict) or type(row.get('id')) is not int or str(row['id']) != str(key)
                                        for key, row in payload[field].items()):
                return False
        if read_json(safe_path(project.path, 'StudentAgeStudio/deleted-talks.json'), {}):
            return False
        cues = read_json(safe_path(project.path, 'StudentAgeStudio/audio-cues.json'), {})
        # Managed BGM exports edit dialogue rows in place. Keep its old snapshot path.
        return isinstance(cues, dict) and not cues.get('bgm')

    @staticmethod
    def _same_story_edges(before, after, previous_folders, folders, catalog_events):
        """Adding an empty event changes the display band, but disconnects no old graph."""
        if previous_folders != folders:
            return False
        for table, fields in (('TalkCfg.json', ('nextTalk', 'nextTalk2', 'option')),
                              ('OptionCfg.json', ('talkId', 'talkId2'))):
            old, new = before.get(table, {}), after.get(table, {})
            if old.keys() != new.keys():
                return False
            for key, row in new.items():
                prior = old[key]
                if row is not prior and any(row.get(field) != prior.get(field) for field in fields):
                    return False
        old = {**catalog_events, **before.get('EvtCfg.json', {})}
        new = {**catalog_events, **after.get('EvtCfg.json', {})}
        if old.keys() - new.keys():
            return False
        for key, row in new.items():
            prior = old.get(key)
            if prior is None:
                if row.get('talkId') or row.get('options'):
                    return False
            elif any(row.get(field) != prior.get(field) for field in ('talkId', 'options')):
                return False
        return True

    @staticmethod
    def _ownership_digest(events, talks, options, folders, band, anchor):
        digest = hashlib.sha256(b'StudentAgeStudio-ownership-v1\0')
        for rows, fields in ((events, ('talkId', 'options')), (talks, ('nextTalk', 'nextTalk2', 'option')),
                             (options, ('talkId', 'talkId2'))):
            digest.update(b'\0table\0')
            for key, row in rows.items():
                digest.update(repr((key, *(row.get(field) for field in fields))).encode('utf-8'))
                digest.update(b'\0')
        digest.update(repr(folders).encode('utf-8'))
        digest.update(repr(None if band is None else sorted(map(str, band))).encode('utf-8'))
        digest.update(repr(sorted(map(str, anchor or []))).encode('utf-8'))
        return digest.digest()

    @staticmethod
    def _previous_owners_digest(previous):
        digest = hashlib.sha256()
        for key in sorted(previous or {}, key=str):
            digest.update(repr((key, tuple(sorted(map(str, (previous or {})[key]))))).encode('utf-8'))
            digest.update(b'\0')
        return digest.digest()

    def _story_ownership(self, project, revision, events, talks, options, folders, previous=None, band=None, anchor=None):
        """One bounded immutable result, keyed by live source revision and every graph input."""
        from event_ownership import ownership
        graph = self._ownership_digest(events, talks, options, folders, band, anchor)
        prior = self._previous_owners_digest(previous)
        cache = getattr(self, '_story_ownership_cache', None)
        if cache and cache['project'] == str(project.path) and cache['revision'] == revision and cache['graph'] == graph and prior in cache['previous']:
            return {key: list(value) for key, value in cache['owners'].items()}
        result = ownership(events, talks, options, folders, previous, band, anchor)
        # ownership() closes forward/retained paths and removes display-only owners;
        # passing that canonical result back as previous is the same fixed point.
        self._story_ownership_cache = {'project': str(project.path), 'revision': revision, 'graph': graph,
                                      'previous': {prior, self._previous_owners_digest(result)},
                                      'owners': {key: tuple(value) for key, value in result.items()}}
        return result

    def _ownership_source_digests(self, project):
        paths = [project.path / ('Cfgs/zh-cn/' + name + '.json') for name in ('TalkCfg', 'OptionCfg', 'EvtCfg')]
        paths += [project.path / 'StudentAgeStudio/editor-state.json', game_cache(self.game) / 'game-catalog.json']
        result = {}
        for path in paths:
            if not path.exists():
                result[str(path)] = None
                continue
            cached = self._revision_file_digests.get(str(path))
            if not cached or cached[0] != file_fingerprint(path):
                return None
            result[str(path)] = cached[1]
        return result

    def _save_event_titles(self, project, payload):
        """Only existing title labels changed: commit EvtCfg without story scans."""
        allowed = {'projectId', 'revision', 'talkGeneration', 'events'}
        if project.original_mode or 'events' not in payload or set(payload) - allowed:
            return None
        incoming = payload['events']
        if not isinstance(incoming, dict): return None
        relative = 'Cfgs/zh-cn/EvtCfg.json'
        try:
            previous = read_json(safe_path(project.path, relative), {})
        except ApiError:
            return None  # Keep unreadable-table handling in the regular save.
        if not isinstance(previous, dict) or set(incoming) != set(previous): return None
        revised = dict(previous)
        changed = False
        for key, row in incoming.items():
            old = previous[key]
            if (not valid_id(key) and key != '0' or not isinstance(row, dict) or not isinstance(old, dict)
                    or type(row.get('id')) is not int or type(old.get('id')) is not int
                    or row['id'] != int(key) or old['id'] != int(key)
                    or 'title' in old and 'title' not in row
                    or 'title' in row and not isinstance(row['title'], str)):
                return None
            old_fields = {k: v for k, v in old.items() if k != 'title'}
            new_fields = {k: v for k, v in row.items() if k != 'title'}
            social_changed = False
            if 'studioSocial' in old or 'studioSocial' in row:
                previous_social, incoming_social = old.get('studioSocial'), row.get('studioSocial')
                if not isinstance(previous_social, dict) or not isinstance(incoming_social, dict): return None
                if ('title' in previous_social) != ('title' in incoming_social): return None
                if 'title' in previous_social:
                    if not isinstance(previous_social['title'], str) or not isinstance(incoming_social['title'], str): return None
                    social_changed = previous_social['title'] != incoming_social['title']
                old_fields['studioSocial'] = {k: v for k, v in previous_social.items() if k != 'title'}
                new_fields['studioSocial'] = {k: v for k, v in incoming_social.items() if k != 'title'}
            # Python equality treats true == 1 and 1 == 1.0. Preserve JSON types
            # so non-title normalization and omitted unknown fields fall back.
            try:
                old_fields = json.dumps(old_fields, sort_keys=True, ensure_ascii=False, allow_nan=False)
                new_fields = json.dumps(new_fields, sort_keys=True, ensure_ascii=False, allow_nan=False)
            except (TypeError, ValueError):
                return None
            if old_fields != new_fields: return None
            title_changed = ('title' in old) != ('title' in row) or old.get('title') != row.get('title')
            if title_changed or social_changed:
                revised[key] = dict(old)
                if title_changed: revised[key]['title'] = row['title']
                if social_changed: revised[key]['studioSocial'] = {**previous_social, 'title': incoming_social['title']}
                changed = True
        if not changed: return None
        backup = self.commit(project, {relative: json_bytes(revised)}, payload['revision'])
        revision = self.revision(project)
        advanced = self.talk_segments.saved(project, payload.get('talkGeneration'), revision, story_saved=True) if 'talkGeneration' in payload else None
        return {'ok': True, 'revision': revision, 'backup': backup, 'repairedIds': [],
                **({'talkGenerationAdvanced': advanced} if advanced is not None else {}),
                'warnings': list(getattr(self, 'commit_warnings', []))}

    def save(self, payload):
        with self.lock:
            payload, save_warnings = native_submission_payload(payload)
            project = self.project(payload.get("projectId"), writable=True)
            expected = payload.get("revision")
            save_review.revision(payload, self.revision(project), ApiError, "模组已被其他窗口或游戏修改。")
            if expected != payload['revision'] and 'talkGeneration' in payload:
                generation = self.talk_segments.generations.get(payload['talkGeneration'])
                if generation and generation.identity['path'] == str(project.path.resolve()) and generation.identity['originalMode'] == project.original_mode:
                    self.talk_segments.saved(project, payload['talkGeneration'], payload['revision'], story_saved=True)
            expected = payload['revision']
            pending_folders = getattr(self, '_branch_folder_reconciliation', {}).get(project.id)
            if pending_folders and pending_folders[0] == expected and 'branchFolders' not in payload:
                payload = {**payload, 'branchFolders': clone(pending_folders[1])}
                save_warnings.append(pending_folders[2])
            if 'talkGeneration' in payload:
                self.talk_segments.get(project.id, payload['talkGeneration'])
                if 'talks' in payload:
                    raise ApiError('分段会话只能显式增量提交对话，不能提交部分完整表。')
            title_result = self._save_event_titles(project, payload) if 'saveId' not in payload else None
            if title_result is not None:
                title_result.setdefault('warnings', []).extend(save_warnings)
                return title_result
            owner_source_digests = self._ownership_source_digests(project)
            from text_record_save import save as save_text_records
            from up_audio import needs_text_compile, verified_text_saved
            api = sys.modules[__name__]
            def verified_text_markers(path, before, after):
                verified_text_saved(project, path, before, after, api)
                from native_condition_migration import verified_text_saved as condition_text_saved
                condition_text_saved(project, path, before, after, api)
            fast_result = None if needs_text_compile(project, payload, api) else save_text_records(
                self, project, {k: v for k, v in payload.items() if k != 'complete'}, api,
                on_verified=verified_text_markers)
            if fast_result is not None:
                fast_result.setdefault('warnings', []).extend(save_warnings)
                return fast_result
            catalog = self.catalog()
            all_maps, unreadable = self.story_save_maps(project, payload)
            payload = dict(payload)
            # A partial table must never enter the legacy missing-row deletion path.
            # Expand explicit deltas against this exact revision while holding the save lock.
            restored = {str(k) for k, v in (payload.get('replacements') or {}).items() if v == 'native'} if isinstance(payload.get('replacements'), dict) else set()
            if restored: payload['replacements'] = {k: v for k, v in payload['replacements'].items() if str(k) not in restored}
            if 'talkPatch' in payload:
                patch = payload.pop('talkPatch')
                if 'talks' in payload or not isinstance(patch, dict) or set(patch) != {'version', 'upsert', 'deleted'} or type(patch.get('version')) is not int or patch['version'] != 1:
                    raise ApiError('对话增量保存格式无效；原文件未修改。')
                if 'TalkCfg.json' in unreadable:
                    raise ApiError('对话原文件无法读取，不能合并增量；原文件未修改。', 409, 'conflict')
                rows, deleted = patch['upsert'], patch['deleted']
                if not isinstance(rows, dict) or not isinstance(deleted, list) or any(not valid_id(v) or isinstance(v, bool) for v in deleted):
                    raise ApiError('对话增量记录或删除列表无效；原文件未修改。')
                validate_map(rows, 'TalkCfg.json', allow_zero=True)
                if set(rows) & {str(v) for v in deleted}:
                    raise ApiError('同一对话不能同时修改和删除；原文件未修改。')
                current = {**self.catalog_rows('TalkCfg', catalog), **all_maps.get('TalkCfg.json', {})}
                prior = tombstones(read_json(safe_path(project.path, 'StudentAgeStudio/deleted-talks.json'), {}), all_maps.get('TalkCfg.json', {}))
                for key in prior: current.pop(key, None)
                for key in deleted: current.pop(str(key), None)
                current.update(rows)
                payload['talks'] = current
                payload['deletedIds'] = [v for v in dict.fromkeys([*payload.get('deletedIds', []), *deleted]) if str(v) not in restored]
            if project.original_mode:
                for name, filename in TABLES.items():
                    if name in payload:
                        payload[name] = repair_map(payload[name], filename, allow_zero=True, warnings=save_warnings)
                        payload[name] = self.preserve_editing_rows(project, filename[:-5], payload[name])
            unwritten = []
            for name, filename in TABLES.items():
                if name in payload and filename in unreadable:
                    # A partially loaded project sends the unchanged reference
                    # map too. Never serialize that placeholder over a bad file.
                    if payload[name] != catalog.get(name, {}):
                        save_warnings.append(unreadable[filename].message + "。为避免覆盖损坏的文件，这张表的修改未写入。"); unwritten.append(name)
                    del payload[name]
            premise_state = read_json(safe_path(project.path, 'StudentAgeStudio/editor-state.json'), {})
            simple_snapshot = self._simple_story_snapshot(project, payload, all_maps, premise_state)
            original_maps = {name: dict(rows) for name, rows in all_maps.items()} if simple_snapshot else clone(all_maps)
            original_talks = original_maps.get("TalkCfg.json", {})
            catalog_talks = self.catalog_rows("TalkCfg", catalog)
            previous_options = set(all_maps.get("OptionCfg.json", {}))
            touched = set()
            for name, filename in TABLES.items():
                if name not in payload:
                    continue
                old = all_maps.get(filename, {})
                inherited = self.catalog_rows(filename[:-5], catalog)
                incoming = repair_map(payload[name], filename, allow_zero="0" in old or "0" in inherited, warnings=save_warnings)
                if filename in ("TalkCfg.json", "OptionCfg.json"):
                    # Original lines shown for an event are not mod content until edited.
                    inherited = {**inherited, **self.original_dialogue.rows(filename[:-5], [key for key in incoming if key not in old])}
                revised = {}
                for key, row in incoming.items():
                    if key not in old and inherited.get(key) == row:
                        continue
                    # all_maps is a private working copy from disk; original_maps
                    # above is the independent rollback/comparison snapshot. Reuse
                    # unchanged working rows instead of deep-copying every dialogue
                    # again when the user changed only one line in a large table.
                    if key in old and same(row, old[key]) and not (filename == "TalkCfg.json" and row.get("roleName") == ""):
                        revised[key] = old[key]
                    else:
                        revised[key] = clone(row) if payload.get('complete') else {**old.get(key, {}), **clone(row)}
                    if filename == "TalkCfg.json" and revised[key].get("roleName") == "":
                        revised[key]["roleName"] = None
                all_maps[filename] = revised
                if revised != old or any(row is not old[key] and not same(row, old[key]) for key, row in revised.items()): touched.add(filename)
            if 'events' in payload:
                from map_events import sync as sync_map_events
                sync_map_events(payload['events'], all_maps, touched, self.catalog_rows('MapCfg'), self.catalog_rows('EvtTypeCfg'), unreadable)
            # Automatic renumbering already rewrote the editor's own tables; tables
            # it never loads (goals, phone messages, space content…) follow here.
            id_mappings = payload.get("idMappings") or {}
            if id_mappings:
                if not isinstance(id_mappings, dict) or any(t not in ("TalkCfg", "OptionCfg", "EvtCfg") or not isinstance(m, dict) or any(not valid_id(k) or not valid_id(v) for k, v in m.items()) for t, m in id_mappings.items()):
                    save_warnings.append("编号映射格式无效，其他配置表中的引用未同步改写。"); id_mappings = {}
                if unreadable:
                    save_warnings.append(next(iter(unreadable.values())).message + "。该文件中的引用未同步整理后的编号。")
                id_mappings = {t: {str(int(k)): int(v) for k, v in m.items()} for t, m in id_mappings.items()}
                sent = {TABLES[name] for name in TABLES if name in payload}
                for filename in list(all_maps):
                    if filename in sent or filename in ("TalkCfg.json", "OptionCfg.json", "EvtCfg.json"):
                        continue
                    rewritten = self.record_ids.rewrite(filename[:-5], all_maps[filename], id_mappings)
                    if rewritten != all_maps[filename]:
                        all_maps[filename] = rewritten
                        touched.add(filename)
            from event_ownership import ownership, deletion, still_used
            if not isinstance(premise_state, dict):
                save_warnings.append('编辑记录格式无效，已重建。'); premise_state = {}
            old_owners = premise_state.get('talkOwners', {})
            try: self.validate_talk_owners(old_owners)
            except ApiError: old_owners = {}
            removed_event_ids = set(original_maps.get('EvtCfg.json', {})) - set(all_maps.get('EvtCfg.json', {})) - set(self.catalog_rows('EvtCfg', catalog))
            # A rename is not an event deletion: pinned/shared children remain attached.
            removed_event_ids -= {old for old,new in id_mappings.get('EvtCfg',{}).items() if str(new) in all_maps.get('EvtCfg.json',{})}
            cascade_deleted = set()
            if removed_event_ids:
                if unreadable: save_warnings.append(next(iter(unreadable.values())).message + '。该文件中对被删事件的引用未检查。')
                cascade_deleted, cascade_options = deletion({**self.catalog_rows('EvtCfg', catalog), **original_maps.get('EvtCfg.json', {})}, original_talks,
                    original_maps.get('OptionCfg.json', {}), premise_state.get('branchFolders', {}), old_owners, removed_event_ids, {**self.catalog_rows('InteractCfg',catalog),**all_maps.get('InteractCfg.json', {})},catalog_talks, band=set(original_maps.get('EvtCfg.json', {})))
                migrating={str(v) for v in payload.get('_idleChatMigration',[])}
                if migrating:
                    from event_ownership import interaction_talks
                    if not migrating<=removed_event_ids or any((original_maps.get('EvtCfg.json',{}).get(e,{}).get('studioSocial') or {}).get('kind') not in ('talk','loveTalk') for e in migrating):save_warnings.append('闲聊转换记录已变化，本次按普通删除处理。');migrating=set()
                    kept=interaction_talks(all_maps.get('InteractCfg.json',{}),all_maps.get('TalkCfg.json',{}),all_maps.get('OptionCfg.json',{}))
                    cascade_deleted-=kept
                    cascade_options-={str(o) for t in kept for o in all_maps.get('TalkCfg.json',{}).get(t,{}).get('option',[])}
                # What another event leads to by now, connected in this very save, is no longer the deleted event's alone.
                used_talks, used_options = still_used({**self.catalog_rows('EvtCfg', catalog), **all_maps.get('EvtCfg.json', {})}, all_maps.get('TalkCfg.json', {}), all_maps.get('OptionCfg.json', {}), old_owners, removed_event_ids, cascade_deleted)
                cascade_deleted -= used_talks; cascade_options -= used_options
                for t in cascade_deleted: all_maps.setdefault('TalkCfg.json', {}).pop(t, None)
                for o in cascade_options: all_maps.setdefault('OptionCfg.json', {}).pop(o, None)
                for name, field in [('TalkCfg.json','option'), ('EvtCfg.json','options')]:
                    for row in all_maps.get(name, {}).values():
                        if isinstance(row.get(field),list): row[field]=[o for o in row[field] if str(o) not in cascade_options]
                for row in all_maps.get('ActionEvtCfg.json', {}).values():
                    if isinstance(row.get('evts'),list): row['evts']=[e for e in row['evts'] if str(e) not in removed_event_ids]
                for row in all_maps.get('ActionCfg.json', {}).values():
                    if str(row.get('evtId')) in removed_event_ids: row['evtId']=0
                for event_id in removed_event_ids:
                    binding=original_maps.get('EvtCfg.json',{}).get(event_id,{}).get('studioSocial',{})
                    if event_id not in migrating and binding.get('interactionId'):all_maps.get('InteractCfg.json',{}).pop(str(binding['interactionId']),None)
                    if binding.get('unlockedActionId'):all_maps.get('ActionCfg.json',{}).pop(str(binding['unlockedActionId']),None)
                # Gift entry conditions reference the owning event; remove its dialogue slots before reference validation.
                for key,row in list(all_maps.get('GiftEvtCfg.json', {}).items()):
                    slots={i for i,roots in enumerate(row.get('talkId',[])) if isinstance(roots,list) and any(str(t) in cascade_deleted for t in roots)}
                    # A reaction that belonged to the event goes with it. Another one only loses the dialogue it had borrowed.
                    mine={v.get('index') for e in removed_event_ids for v in original_maps.get('EvtCfg.json',{}).get(e,{}).get('studioGiftBindings') or [] if isinstance(v,dict) and str(v.get('id'))==key}
                    for i in slots-mine:row['talkId'][i]=[t for t in row['talkId'][i] if str(t) not in cascade_deleted]
                    slots&=mine
                    if not slots: continue
                    for field in ('npc','talkId','type'):
                        if isinstance(row.get(field),list):row[field]=[v for i,v in enumerate(row[field]) if i not in slots]
                    if not row.get('npc'):all_maps['GiftEvtCfg.json'].pop(key,None)
                    for remaining in all_maps.get('EvtCfg.json',{}).values():
                        if not isinstance(remaining.get('studioGiftBindings'),list):continue
                        remaining['studioGiftBindings']=[{**v,'index':int(v.get('index',0))-sum(i<int(v.get('index',0)) for i in slots)} if str(v.get('id'))==key else v for v in remaining['studioGiftBindings'] if str(v.get('id'))!=key or int(v.get('index',0)) not in slots]
                for row in all_maps.get('InteractCfg.json', {}).values():
                    if str(row.get('talkId')) in cascade_deleted: row['talkId'] = 0  # the chat itself, its person and conditions stay
            reconciled_state = {} if simple_snapshot else clone(premise_state)
            if 'premises' in payload: reconciled_state['premises'] = clone(payload['premises'])
            reconcile_premises(reconciled_state, premise_state, all_maps, original_maps)
            payload = {**payload, 'premises': reconciled_state.get('premises', {})}
            for filename, rows in all_maps.items():
                if rows != original_maps.get(filename): touched.add(filename)
            removed_events = set(original_maps.get("EvtCfg.json", {})) - set(all_maps.get("EvtCfg.json", {})) - set(self.catalog_rows("EvtCfg", catalog))
            if removed_events:
                if unreadable:
                    save_warnings.append(next(iter(unreadable.values())).message + "。该文件中对被删事件的引用未检查。")
                try: references = self.deletion_references(project, "EvtCfg", removed_events, all_maps.get("EvtCfg.json", {}), proposed_maps=all_maps)
                except ApiError as error: references = []; save_warnings.append('未能检查事件引用：' + error.message)
                if references:
                    save_warnings.append("已删除仍被引用的事件，以下位置的引用需要自行调整：" + "；".join(references))
            deleted = payload.get("deletedIds", [])
            if not isinstance(deleted, list): deleted = []
            if any(not valid_id(ident) for ident in deleted):
                save_warnings.append("待删除对话编号中有无效项，已忽略。"); deleted = [ident for ident in deleted if valid_id(ident)]
            # Omitted rows are not implicit deletions. Merge them
            # from disk; only explicit deletions and existing tombstones stay removed.
            removed = set(str(ident) for ident in deleted) | cascade_deleted
            if "talks" in payload:
                prior_markers = tombstones(read_json(project.path / "StudentAgeStudio/deleted-talks.json", {}), original_talks)
                undeclared = set(original_talks) - set(payload["talks"]) - removed - set(prior_markers) - restored
                if undeclared:
                    sample = ", ".join(sorted(undeclared)[:5])
                    save_review.warn(ApiError, "对话表未提交 " + str(len(undeclared)) + " 行（例如 " + sample +
                                     "）。已保留磁盘上的这些对话，只写入已提交的修改。")
                    payload['talks'] = {**{key: original_talks[key] for key in undeclared}, **payload['talks']}
                    all_maps.setdefault('TalkCfg.json', {}).update({key: original_talks[key] for key in undeclared})
                removed.update(set(original_talks) - set(payload["talks"]) - set(prior_markers) - restored)
                if payload.get("_fullCatalogTable") == "TalkCfg" or isinstance(catalog.get("talks"), dict):
                    removed.update(set(catalog_talks) - set(payload["talks"]))
            if unreadable and (removed or ('options' in payload and previous_options - set(payload['options']))):
                error = next(iter(unreadable.values()))
                save_warnings.append(error.message + '。该文件中对被删对话或选项的引用未检查。')
            replacements = payload.get("replacements") or {}
            if not isinstance(replacements, dict):
                save_warnings.append("对话替换关系格式无效，已忽略。"); replacements = {}
            prior_deleted = read_json(safe_path(project.path, "StudentAgeStudio/deleted-talks.json"), {})
            prior_redirects = tombstones(prior_deleted, original_talks)
            redirects = {k: v for k, v in clone(prior_redirects).items() if k not in restored}
            # Existing native redirect overrides must survive even before a base-game catalog is exported.
            native_tombstones = set(prior_redirects).intersection(original_talks)
            for key in removed:
                if key in cascade_deleted:
                    values = []
                elif key in replacements:
                    values = replacements[key]
                    if isinstance(values, int):
                        values = [values] if values else []
                    if not isinstance(values, list) or any(not valid_id(value) for value in values):
                        save_warnings.append("对话 " + str(key) + " 的替换目标无效，已按无后续处理。"); values = []
                elif key in redirects:
                    values = redirects[key]
                else:
                    row = original_talks.get(key, catalog_talks.get(key, {}))
                    following = row.get("nextTalk") or []
                    values = following if not row.get("check") and not row.get("option") and len(following) <= 1 else []
                redirects[key] = [int(value) for value in values if str(value) != key]
            # Restoring an ID through undo should remove its old tombstone.
            for key in list(redirects):
                if "talks" in payload and key not in removed and key in payload["talks"]:
                    redirects.pop(key)

            def resolve(value, seen=None):
                key = str(value)
                if key not in redirects:
                    return [value]
                seen = set() if seen is None else set(seen)
                if key in seen:
                    return []
                seen.add(key)
                result = []
                for following in redirects[key]:
                    result.extend(resolve(following, seen))
                return result

            redirects = {key: [int(value) for value in resolve(int(key))] for key in redirects}
            normalized_external_entries = {}
            if redirects and 'externalDialogueFolders' in payload:
                from external_usages import entry_values
                external_entries_before = entry_values(premise_state.get('externalDialogueFolders', {}), all_maps)
            if redirects:
                base_talk_ids = set(catalog_talks)
                if isinstance(catalog.get("baseTalkIds"), list):
                    base_talk_ids.update(str(ident) for ident in catalog["baseTalkIds"] if valid_id(ident))
                all_maps.setdefault("TalkCfg.json", {})
                for filename, table in all_maps.items():
                    if not isinstance(table, dict):
                        continue
                    before = json_bytes(table)
                    for row in table.values():
                        if not isinstance(row, dict):
                            continue
                        for field in ('talks', 'talks2') if filename == 'NegotiationCfg.json' else ():  # opening, success, failure: each keeps its place
                            if isinstance(row.get(field), list) and any(str(ident) in redirects for ident in row[field]):
                                row[field] = [next(iter(resolve(ident)), 0) if str(ident) in redirects else ident for ident in row[field]]
                                if not any(row[field]): row[field] = []
                        for field in TALK_FIELDS.intersection(row):
                            value = row[field]
                            if isinstance(value, list) and all(isinstance(entry, int) and not isinstance(entry, bool) for entry in value):
                                row[field] = [target for ident in value for target in resolve(ident)]
                            elif filename == 'GiftEvtCfg.json' and field == 'talkId' and isinstance(value, list):
                                # One dialogue list per recipient; preserve slot alignment.
                                row[field] = [[target for ident in entry for target in resolve(ident)]
                                              if isinstance(entry, list) else entry for entry in value]
                            elif isinstance(value, int) and not isinstance(value, bool) and str(value) in redirects:
                                targets = resolve(value)
                                if len(targets) > 1:
                                    save_warnings.append("删除对话后，" + filename[:-5] + " #" + str(row.get("id", "")) + " 只能指向一句对话，已使用第一个替代对话。")
                                row[field] = targets[0] if targets else 0
                    if filename == "TalkCfg.json":
                        for key in redirects:
                            if key in base_talk_ids or key in native_tombstones:
                                table[key] = inert_talk(key, redirects[key])
                            else:
                                table.pop(key, None)
                    if json_bytes(table) != before:
                        touched.add(filename)
            if redirects and 'externalDialogueFolders' in payload:
                external_entries_after = entry_values(premise_state.get('externalDialogueFolders', {}), all_maps)
                normalized_external_entries = {key: (value, external_entries_after[key]) for key, value in external_entries_before.items() if key in external_entries_after and value != external_entries_after[key]}
            removed_options = set()
            if "options" in payload or cascade_deleted:
                removed_options = previous_options - set(all_maps.get("OptionCfg.json", {}))
                # An original option that is no longer overridden is simply the original again.
                if removed_options: removed_options -= set(self.original_dialogue.rows('OptionCfg', sorted(removed_options))) | set(self.catalog_rows('OptionCfg', catalog))
                for row in all_maps.get("TalkCfg.json", {}).values():
                    if isinstance(row, dict) and isinstance(row.get("option"), list):
                        old = row["option"]
                        row["option"] = [ident for ident in old if str(ident) not in removed_options]
                        if row["option"] != old:
                            touched.add("TalkCfg.json")
            changes = {}
            prior_cues = self.audio_cues(project, original_talks)
            if "audioCues" in payload or redirects or id_mappings or any(prior_cues.get(k) for k in ('bgm', 'sfx', 'nativeAudio', 'upAudio')) and any(k in payload for k in ('talks', 'events', 'options')):
                import up_audio
                previous_audio = up_audio.remap(prior_cues, id_mappings.get('TalkCfg', {}))
                incoming_cues = clone(payload.get("audioCues", previous_audio))
                deleted_talks = set(redirects)
                if isinstance(incoming_cues, dict) and isinstance(incoming_cues.get("sfx", {}), dict) and isinstance(incoming_cues.get("bgm", []), list):
                    incoming_cues["sfx"] = {key: value for key, value in incoming_cues.get("sfx", {}).items() if key not in deleted_talks}
                    kept_groups = []
                    for group in incoming_cues.get("bgm", []):
                        if isinstance(group, dict) and isinstance(group.get("talkIds"), list):
                            previous_members = group["talkIds"]
                            group["talkIds"] = [ident for ident in group["talkIds"] if str(ident) not in deleted_talks]
                            if previous_members and not group["talkIds"]: continue
                        kept_groups.append(group)
                    incoming_cues["bgm"] = kept_groups
                    if isinstance(incoming_cues.get("nativeAudio"), dict):
                        incoming_cues["nativeAudio"] = {key: value for key, value in incoming_cues["nativeAudio"].items() if key not in deleted_talks}
                from audio_drafts import save as save_audio_draft
                audio_changes, audio_touched, audio_notes = save_audio_draft(
                    self, project, incoming_cues, previous_audio, all_maps, original_talks, sys.modules[__name__])
                if previous_audio != prior_cues:  # lines with other numbers: the file still names the old ones, although nothing else about the sounds has changed
                    audio_changes.setdefault('StudentAgeStudio/audio-cues.json', json_bytes(previous_audio))
                changes.update(audio_changes); touched.update(audio_touched)
                save_warnings.extend(audio_notes)
                for issue in audio_notes: save_review.note(issue)
            canonical_deleted = nested_deletions(redirects)
            if canonical_deleted != prior_deleted:
                changes["StudentAgeStudio/deleted-talks.json"] = json_bytes(canonical_deleted)
            state = dict(premise_state) if simple_snapshot else read_json(safe_path(project.path, "StudentAgeStudio/editor-state.json"), {})
            if not isinstance(state, dict):
                save_warnings.append("编辑记录格式无效，已重建。"); state = {}
            old_state = dict(state) if simple_snapshot else clone(state)
            if 'externalDialogueFolders' in payload:
                from external_dialogues import folders as external_folders
                external_owners=ownership({**self.catalog_rows('EvtCfg',catalog), **all_maps.get('EvtCfg.json',{})}, {**self.catalog_rows('TalkCfg',catalog), **all_maps.get('TalkCfg.json',{})}, all_maps.get('OptionCfg.json',{}), state.get('branchFolders',{}), state.get('talkOwners',{}), band=set(all_maps.get('EvtCfg.json', {})))
                previous_external=state.get('externalDialogueFolders',{})
                shared_external={str(i) for f in (previous_external.values() if isinstance(previous_external, dict) else []) if isinstance(f, dict) and f.get('uses') for i in (f.get('talkIds', []) if isinstance(f.get('talkIds', []), list) else [])} | {str(i) for i in (state.get('externalDialogueIds', []) if isinstance(state.get('externalDialogueIds', []), list) else [])}
                external_rows={k:v for k,v in all_maps.get('TalkCfg.json',{}).items() if not external_owners.get(k) or k in shared_external}
                external_notes=[]
                from external_dialogues import without as without_deleted
                gone_external={k for k in redirects if k not in all_maps.get('TalkCfg.json',{})}
                groups=external_folders(without_deleted(payload['externalDialogueFolders'],gone_external),external_rows,sys.modules[__name__],external_notes)
                if 'externalDialogueIds' in payload:
                    external_ids=[i for i in payload['externalDialogueIds'] if str(i) not in gone_external] if isinstance(payload['externalDialogueIds'],list) else payload['externalDialogueIds']
                    if not isinstance(external_ids,list) or any(type(i)!=int or str(i) not in external_rows for i in external_ids):
                        external_notes.append('事件外对话归属尚未完成，已保留草稿。')
                    state['externalDialogueIds']=clone(external_ids)
                from external_usages import apply_draft as apply_external_uses
                state['externalDialogueFolders'], usage_notes = apply_external_uses(self,project,groups,previous_external,all_maps,touched,sys.modules[__name__],normalized_external_entries)
                external_notes.extend(usage_notes); save_warnings.extend(external_notes)
                for issue in external_notes: save_review.note(issue)
            from event_gift_folders import sync as sync_event_gift_folders
            if simple_snapshot and 'externalDialogueFolders' in state:
                # Gift binding sync edits nested folder metadata in place. Keep
                # old_state independent so a metadata-only unbind is committed.
                state['externalDialogueFolders'] = clone(state['externalDialogueFolders'])
            stored_external = state.get('externalDialogueFolders', {})
            safe_external = isinstance(stored_external, dict) and all(isinstance(f, dict) and isinstance(f.get('talkIds', []), list) and isinstance(f.get('uses', []), list) and all(isinstance(u, dict) for u in f.get('uses', [])) for f in stored_external.values())
            if safe_external and not ('externalDialogueFolders' in payload and external_notes):
                sync_event_gift_folders(state, all_maps, touched, external_edit='externalDialogueFolders' in payload, previous=old_state.get('externalDialogueFolders',{}))
            if "protagonistGender" in payload:
                gender=payload["protagonistGender"]
                if type(gender) is not int or gender not in (1,2): gender = 1
                state["protagonistGender"]=gender
            if "eventGrades" in payload:
                grades=payload["eventGrades"]
                if not isinstance(grades,dict): grades = {}
                grades = {key: value for key, value in grades.items() if (key == "all" or valid_id(key)) and type(value) is int and value in (0, 1)}
                state["eventGrades"]={str(key):value for key,value in grades.items() if key=="all" or str(key) in all_maps.get("EvtCfg.json",{})}
            lighting = {}
            for ident, row in all_maps.get("TalkCfg.json", {}).items():
                value = row.get("studioLighting", {})
                if not isinstance(value, dict) or any(not str(role).isdigit() or not isinstance(enabled, bool) for role, enabled in value.items()):
                    save_warnings.append('对话 ' + str(ident) + ' 的人物高光设置无效，已清除。')
                    if simple_snapshot:
                        row = clone(row); all_maps['TalkCfg.json'][ident] = row
                    row["studioLighting"] = {}; touched.add("TalkCfg.json"); value = {}
                # The current speaker cannot be dimmed, including by old editor metadata.
                # Game/third-party mods use null for narration as well as [].
                # Interpret it as no speaker without rewriting the source field.
                speakers = {str(role) for role in (row.get("roleIds") or [])}
                canonical = {role: enabled for role, enabled in value.items() if enabled or str(role) not in speakers}
                if canonical != value:
                    if simple_snapshot:
                        row = clone(row); all_maps['TalkCfg.json'][ident] = row
                    row["studioLighting"] = canonical
                    touched.add("TalkCfg.json")
                if canonical:
                    lighting[ident] = clone(canonical)
            if lighting or "lighting" in state:
                state["lighting"] = lighting
            # The old "deleted premise slots" ledger is no longer kept: it never expired and turned into spurious errors.
            state.pop('deletedPremisePairs', None)
            previous_folders = state.get("branchFolders", {})
            incoming_folders = payload.get("branchFolders", previous_folders)
            from branch_folders import reconcile_branch_folders, warning as branch_warning
            incoming_folders, stale_folders = reconcile_branch_folders({**self.catalog_rows('TalkCfg', catalog), **self.folder_natives(incoming_folders)['TalkCfg'], **all_maps.get('TalkCfg.json', {})}, incoming_folders)
            if stale_folders: save_warnings.append(branch_warning(stale_folders))
            try:
                folders = self.normalize_branch_folders(incoming_folders, previous_folders, all_maps, original_maps, catalog, redirects, removed_options)
            except ApiError as error:
                # Saving is never refused over editor bookkeeping: keep every folder that validates on its
                # own, drop the rest, and tell the editor what was left out. The Cfg rows are saved as sent.
                folders, dropped = {}, []
                for key, folder in (incoming_folders if isinstance(incoming_folders, dict) else {}).items():
                    try:
                        folders.update(self.normalize_branch_folders({key: folder}, {key: previous_folders[key]} if key in previous_folders else {}, all_maps, original_maps, catalog, redirects, removed_options))
                    except ApiError as inner:
                        dropped.append(str(key) + '：' + inner.message)
                save_warnings.append('对话夹记录有问题，已保存对话内容并略过 ' + str(len(dropped)) + ' 个对话夹（' + error.message + '）。')
            if "branchFolders" in payload or folders != previous_folders:
                state["branchFolders"] = folders
            proposed_owners = payload.get('talkOwners', old_owners)
            try:
                if proposed_owners is not old_owners: self.validate_talk_owners(proposed_owners)
            except ApiError as error:
                save_warnings.append('对话归属记录无效，已按当前对话连接重新推算（' + error.message + '）。'); proposed_owners = old_owners if isinstance(old_owners, dict) else {}
                try: self.validate_talk_owners(proposed_owners)
                except ApiError: proposed_owners = {}
            # Original connectivity records ownership before a submitted edit
            # disconnects a segment. This also covers non-UI table saves.
            mod_events=set(all_maps.get('EvtCfg.json', {}))
            native_events = self.catalog_rows('EvtCfg', catalog)
            if not redirects and self._same_story_edges(original_maps, all_maps, previous_folders, folders, native_events):
                inferred_owners = old_owners
            else:
                inferred_owners = self._story_ownership(project, expected, {**native_events, **original_maps.get('EvtCfg.json', {})}, original_talks,
                    original_maps.get('OptionCfg.json', {}), previous_folders, old_owners, band=set(original_maps.get('EvtCfg.json', {})))
            known_owners = inferred_owners if proposed_owners is inferred_owners or proposed_owners == inferred_owners else {
                t:list(set(inferred_owners.get(t, [])) | set(proposed_owners.get(t, []))) for t in set(inferred_owners) | set(proposed_owners)}
            current_talks = {t:r for t,r in all_maps.get('TalkCfg.json', {}).items() if t not in redirects} if redirects else all_maps.get('TalkCfg.json', {})
            state['talkOwners'] = self._story_ownership(project, expected, {**native_events, **all_maps.get('EvtCfg.json', {})},
                current_talks, all_maps.get('OptionCfg.json', {}), folders, known_owners, band=mod_events)
            premises = state.get("premises", {})
            if "premises" in payload or premises:
                try:
                    premises = self.normalize_premises(payload.get("premises", premises), premises, all_maps, original_maps, catalog, project)
                except ApiError as error:
                    save_warnings.append('前提记录有问题，本次保存沿用上一次的前提列表（' + error.message + '）。')
                    premises = state.get("premises", {}) if isinstance(state.get("premises"), dict) else {}
                state["premises"] = premises
            if "pinnedIds" in payload:
                state["pinnedIds"] = self.clean_pinned(payload.get("pinnedIds"))
            if "order" in payload:
                order = payload["order"]
                if not isinstance(order, list): order = []
                order = [ident for ident in order if valid_id(ident)]
                talk_map = all_maps.get("TalkCfg.json", {})
                order = list(dict.fromkeys(int(ident) for ident in order if str(ident) in talk_map and str(ident) not in redirects))
                old_order = state.get("order", []) if isinstance(state.get("order"), list) else []
                ordered_ids = set(order)
                for ident in old_order:
                    if valid_id(ident) and int(ident) not in ordered_ids and str(ident) not in redirects:
                        order.append(int(ident)); ordered_ids.add(int(ident))
                ordered_map = {str(ident): talk_map[str(ident)] for ident in order if str(ident) in talk_map}
                ordered_map.update({key: row for key, row in talk_map.items() if key not in ordered_map})
                if list(ordered_map) != list(talk_map):
                    all_maps["TalkCfg.json"] = ordered_map
                    touched.add("TalkCfg.json")
                state["order"] = order
            if payload.get('saveId') or id_mappings:
                import save_all
                save_all.log_save(state, payload.get('saveId'), id_mappings)
            if state != old_state:
                changes["StudentAgeStudio/editor-state.json"] = json_bytes(state)
            # Story actions have no native references into these space settings.
            # Refuse the entire transaction if future normalization/ID code ever
            # attempts to cross this boundary; never silently reset or drop fields.
            space_settings = {'KZoneProfileCfg.json', 'KZoneAvatarCfg.json',
                              'KZoneFontCfg.json', 'KZoneColorCfg.json'}
            unexpected = touched & space_settings
            if unexpected:
                raise ApiError('剧情保存意外涉及空间设置，已取消本次写入并保留草稿：' +
                               '、'.join(sorted(unexpected)), 409, 'save_scope')
            changes.update({"Cfgs/zh-cn/" + filename: json_bytes(all_maps[filename]) for filename in touched})
            if id_mappings:  # chapters of an outline and romance rules name events and options as well
                try:
                    changes.update(self.record_ids.editor_changes(project, id_mappings, ('outlines.json', 'character-romance.json')))
                except (ApiError, TypeError, ValueError, AttributeError):
                    save_warnings.append('剧情大纲或恋爱条件的文件格式无效，其中的引用未同步整理后的编号。')
            backup = self.commit(project, changes, expected)
            revision = self.revision(project)
            # Advance the memo only if the actual sources match exactly what the
            # validated transaction read/wrote. An external edit invalidates it.
            cache = getattr(self, '_story_ownership_cache', None)
            if cache and cache['project'] == str(project.path) and cache['revision'] == expected and owner_source_digests is not None:
                planned = dict(owner_source_digests)
                for relative, data in changes.items():
                    path = str(project.path / relative)
                    if path in planned: planned[path] = hashlib.sha256(data).digest()
                if self._ownership_source_digests(project) == planned:
                    cache['revision'] = revision
            generation_advanced = self.talk_segments.saved(project, payload.get('talkGeneration'), revision, story_saved=True) if 'talkGeneration' in payload else None
            return {"ok": True, "revision": revision, "backup": backup, "repairedIds": list(redirects),
                    **({'talkGenerationAdvanced': generation_advanced} if generation_advanced is not None else {}),
                    "branchFolders": folders, "premises": premises, "talkOwners": state["talkOwners"], "unwritten": unwritten,
                    "warnings": [error.message + '。此次保存保留了此文件的原始内容。' for error in unreadable.values()] + save_warnings + list(getattr(self, 'commit_warnings', []))}

    def create(self, name):
        with self.lock:
            self.mods.mkdir(parents=True, exist_ok=True)
            package = "STUDIO_" + time.strftime("%Y%m%d") + "_" + secrets.token_hex(4).upper()
            path = self.mods / package
            path.mkdir(exist_ok=False)
            try:
                (path / "Cfgs/zh-cn").mkdir(parents=True)
                for folder in ("Textures/Bg", "Textures/Role", "Textures/CG", "Audios"):
                    (path / folder).mkdir(parents=True)
                manifest = {"title": display_name(name), "description": "使用学生时代创作工坊创建", "tags": [], "dependencies": [],
                            "visible": 2, "metadata": {"id": 0, "version": "1.0.0", "packageId": package}}
                atomic_write(path / "manifest.json", json_bytes(manifest))
                for filename in TABLES.values():
                    atomic_write(path / "Cfgs/zh-cn" / filename, b"{}\n")
            except Exception:
                shutil.rmtree(path)
                raise
            return next(project.public() for project in self.projects() if project.path == path)

    def duplicate(self, project_id, name):
        with self.lock:
            source = self.project(project_id)
            created = self.create(name or source.name + "（本地副本）")
            destination = self.project(created["id"], writable=True)
            try:
                total = 0
                before_revision = self.revision(source)
                for root, directories, files in os.walk(source.path, followlinks=False):
                    base = Path(root)
                    directories[:] = [entry for entry in directories if not (base / entry).is_symlink()
                                      and not excluded_entry(base / entry, source.path)]
                    for filename in files:
                        file = base / filename
                        if excluded_entry(file, source.path) or file.is_symlink() or not inside(file, source.path):
                            continue
                        relative = file.relative_to(source.path)
                        if relative == Path("manifest.json") or relative.parts[0] == 'StudentAgeStudio' and file.name in workshop_publish.BINDING_FILES:
                            continue
                        total += file.stat().st_size
                        if total > 4 * 1024 * 1024 * 1024:
                            raise ApiError("模组素材超过 4 GB，复制已停止。", 413)
                        target = safe_path(destination.path, relative)
                        target.parent.mkdir(parents=True, exist_ok=True)
                        try:
                            stable_copy(file, target)
                        except OSError as error:
                            raise ApiError('无法复制模组文件：' + str(relative) + '。' + wording.why(error) + '。请等待其他程序写入完成后重试。', 422, 'copy_file_unavailable') from error
                manifest = read_json(source.path / "manifest.json", {})
                metadata = manifest.get("metadata") or {}
                manifest["title"] = display_name(name, source.name + "（本地副本）")
                manifest["metadata"] = {**metadata, "id": 0, "packageId": destination.package}
                atomic_write(destination.path / "manifest.json", json_bytes(manifest))
                # Resource paths identify a mod by packageId, not by workshop folder number.
                warnings_list = []
                for file in [*self.cfg_files(destination).values(), *[p for p in [destination.path/"StudentAgeStudio/goal-images.json"] if p.is_file()]]:
                    try: data = read_json(file, {})
                    except ApiError as error:
                        warnings_list.append(error.message + '。副本保留了此文件的原始内容。')
                        continue
                    def remap(value):
                        if isinstance(value, dict):
                            return {key: remap(item) for key, item in value.items()}
                        if isinstance(value, list):
                            return [remap(item) for item in value]
                        if isinstance(value, str):
                            match = re.match(r"^(Mods[\\/])([^\\/]+)([\\/].*)$", value, re.IGNORECASE)
                            if match and match.group(2).casefold() in {source.package.casefold(), source.path.name.casefold()}:
                                return match.group(1) + destination.package + match.group(3)
                        return value
                    remapped = remap(data)
                    if remapped != data:
                        atomic_write(file, json_bytes(remapped))
                if self.revision(source) != before_revision:
                    raise ApiError('另一编辑器在复制过程中保存了模组，请重试创建副本。原模组未修改。', 409, 'copy_conflict')
                result = self.project(created["id"]).public()
                if warnings_list: result['warnings'] = warnings_list
                return result
            except Exception:
                shutil.rmtree(destination.path)
                raise

    @staticmethod
    def table_name(value):
        name = str(value or "")
        if name.endswith(".json"):
            name = name[:-5]
        if not re.fullmatch(r"[A-Za-z][A-Za-z0-9_]*Cfg", name):
            raise ApiError("配置表名称无效。")
        return name

    def table_schema(self, name, rows=None):
        catalog = self.catalog()
        schemas = catalog.get("schemas", catalog.get("tableSchemas", {}))
        schema = schemas.get(name) if isinstance(schemas, dict) else None
        schema = clone(schema) if isinstance(schema, dict) and schema else clone(gameplay_features.PACKED.get(name) or {})  # known without the game as well
        # Ending tables carry the game's playing rules (stage/type choices), newer than an older extracted catalog.
        if name in ('MinigameCfg', 'MinigameActionCfg', 'LovePhotoboothCfg', 'NegotiationChatCfg', 'EndingPartCfg', 'EndingOptionCfg') or name == 'GiftEvtCfg' and not schema:
            schema = clone(gameplay_features.PACKED[name])
        if name in gameplay_features.schemas():
            schema = clone(gameplay_features.schemas()[name])
        schema.setdefault("name", name)
        schema.setdefault("label", {"EvtCfg": "剧情事件", "TalkCfg": "对话", "OptionCfg": "对话选项", "PersonCfg": "人物",
                                     "ModFaceCfg": "人物表情", "BgCfg": "场景背景", "CGCfg": "CG 插画", "AudioCfg": "音频", "EndingPartCfg": "结局片段"}.get(name, name + ".json"))
        schema.setdefault("category", "剧情" if name in {"EvtCfg", "TalkCfg", "OptionCfg", "EndingCfg", "EndingPartCfg"}
                          else "人物" if "Person" in name or name == "ModFaceCfg" else "素材" if name in {"BgCfg", "CGCfg", "AudioCfg"} else "玩法与配置")
        if not isinstance(schema.get("fields"), list):
            schema["fields"] = []
        known = {field.get("name") for field in schema["fields"] if isinstance(field, dict)}
        samples = list((rows or {}).values())[:200]
        for row in samples:
            if not isinstance(row, dict):
                continue
            for field, value in row.items():
                if field in known:
                    continue
                kind = ("bool" if isinstance(value, bool) else "int" if isinstance(value, int) else "float" if isinstance(value, float)
                        else "string" if isinstance(value, str) else "array" if isinstance(value, list) else "object" if isinstance(value, dict) else "unknown")
                schema["fields"].append({"name": field, "label": field, "type": kind, "advanced": True, "inferred": True})
                known.add(field)
        if "id" not in known:
            schema["fields"].insert(0, {"name": "id", "label": "编号", "type": "int", "required": True})
        if name == "PhoneMsgCfg":
            for field in schema["fields"]:
                key = field["name"]
                if key == "next":field["range"] = {"table":"PhoneMsgCfg"}
                if key == "role":field["range"] = {"table":"PersonCfg"}
                if key == "cond":field["editorType"] = "Condition"
                if key == "effect":field["editorType"] = "Effect"
        if name == "IntentCfg":
            from goal_workbench import FIELD_LABELS
            links = {'npc':'PersonCfg','before':'IntentCfg','finishTalk':'TalkCfg','failTalk':'TalkCfg','renshengguan':'RenshengguanTypeCfg'}
            for field in schema['fields']:
                key = field['name']
                if key in FIELD_LABELS:field['label'] = FIELD_LABELS[key]
                if key in links:field['range'] = {'table':links[key]}
                if key == 'fail':field['editorType'] = 'Effect'
                if key == 'next':field.pop('range', None)
        return schema

    def _table_title(self, name):
        """(label, category, order, has a page of its own) without building the whole field list."""
        own = gameplay_features.schemas().get(name) or self.catalog().get("schemas", {}).get(name) or {}
        plain = self.table_schema(name) if not own.get("label") or not own.get("category") else own
        order = own.get("order", 9999)
        return plain["label"], plain["category"], order if isinstance(order, (int, float)) else 9999, bool(own.get("nativePage"))

    def feature_list(self):
        """The pages this version of the game has something for, and the tables each of them edits."""
        stamp = (self._catalog_stamp or ())[:1]
        if self._features and self._features[0] == stamp: return self._features[1]
        catalog, result = self.catalog(), []
        names = {n.removesuffix(".json") for k in ("tables", "schemas", "tableSchemas") for n in (catalog.get(k) or {}) if re.fullmatch(r"[A-Za-z][A-Za-z0-9_]*Cfg(?:\.json)?", n)}
        names |= {n[:-5] for n in TABLES.values()} | set(gameplay_features.NAMES)
        own = {name for name in names if self._table_title(name)[3]}
        blind = not catalog.get("schemas")  # without the game's data nothing is known about its version: offer every page
        for entry in read_json(Path(__file__).with_name("workshop-features.json"), []):
            name = entry.get("primaryTable")
            if blind or not name or entry["id"] == "external-dialogues" or name in own:
                result.append({"id": entry["id"], "label": entry.get("label"), "description": entry.get("description", ""), "primaryTable": name, "native": entry.get("native", True), "tables": [t for t in entry.get("tables", []) if blind or t in names]})
        known = {t for entry in result for t in entry["tables"]}
        result += [{"id": n, "label": self._table_title(n)[0], "description": "", "primaryTable": n, "native": True, "tables": [n]} for n in sorted(own - known)]
        self._features = (stamp, result)
        return result

    def workshop_info(self, project_id):
        """What every page needs to know when a mod is opened. The list of all tables is asked for on its own."""
        with self.lock, self.catalog_scope():
            project = self.project(project_id)
            self.active_project_id = project.id
            import plugin_mode
            self.catalog()
            return {"project": project.public(), "revision": self.revision(project), "pluginEditing": plugin_mode.editing(project), "features": self.feature_list()}

    def workshop_tables(self, project_id):
        """Every table of the game and of the mod with its name and number of rows."""
        with self.lock, self.catalog_scope():
            project, catalog = self.project(project_id), self.catalog()
            files = self.cfg_files(project)
            names = {n[:-5] for n in files if re.fullmatch(r"[A-Za-z][A-Za-z0-9_]*Cfg\.json", n)} | {n[:-5] for n in TABLES.values()} | set(gameplay_features.NAMES)
            names |= {n.removesuffix(".json") for k in ("tables", "schemas", "tableSchemas") for n in (catalog.get(k) or {}) if re.fullmatch(r"[A-Za-z][A-Za-z0-9_]*Cfg(?:\.json)?", n)}
            result = []
            for name in names:
                source = files.get(name + ".json")
                identity = (file_fingerprint(source) if source else None, (self._catalog_stamp or ())[:1])
                cached = self._workshop_tables.get((str(project.path), name)) if not project.original_mode else None
                if not cached or cached[0] != identity:
                    inherited, broken = self.catalog_rows(name, catalog), False
                    try:
                        local = read_json(source, {}) if source else {}
                        if not isinstance(local, dict): raise ApiError(name + " 配置不是编号表。", 422)
                    except ApiError: local, broken = {}, True
                    mine = set(inherited) | set(local) & set(original_mode._tolerant(self, project, []).get(name, [])) if project.original_mode else set(local)
                    label, category, order, _ = self._table_title(name)
                    cached = (identity, {"name": name, "label": label, "category": category, "order": order, "count": len(set(local) | set(inherited)), "localCount": len(mine), "hasLocal": bool(source), **({"broken": True} if broken else {})})
                    if not project.original_mode:
                        self._workshop_tables[(str(project.path), name)] = cached
                        while len(self._workshop_tables) > 1024: del self._workshop_tables[next(iter(self._workshop_tables))]
                result.append(dict(cached[1]))
            result.sort(key=lambda entry: (entry.pop("order"), entry["category"], entry["name"]))
            return {"tables": result}

    def command_catalog(self, project_id):
        """Read command definitions without enumerating every game configuration table."""
        with self.lock, self.catalog_scope():
            project = self.project(project_id)
            catalog = self.catalog()
            commands = clone(catalog.get("commands", {}))
            def signature(row):
                return json.dumps([len(row.get("template", [])), {key: float(value) if isinstance(value, (int, float)) else value for key, value in row.get("match", {}).items()}], sort_keys=True)
            for kind in ("condition", "effect"):
                bundled = read_json(Path(__file__).with_name(kind + "-templates.json"), [])
                rows = commands.setdefault(kind, [])
                if kind == 'condition':
                    # Old extracted catalogs may still advertise Studio-only opcodes.
                    from native_condition_migration import is_owned
                    rows[:] = [row for row in rows if not (isinstance(row, dict) and is_owned(row.get('template')))]
                    bundled = [row for row in bundled if not (isinstance(row, dict) and is_owned(row.get('template')))]
                    # Existing extracted catalogs retain the old non-holiday choice.
                    # Update the picker only; authored condition rows remain untouched.
                    for row in rows:
                        if isinstance(row, dict) and row.get('template', [])[:2] == [2, 8]:
                            for parameter in row.get('parameters', []):
                                if parameter.get('index') == 2:
                                    for choice in parameter.get('choices', []):
                                        if choice.get('id') == 0:
                                            choice['id'] = -1
                existing = {signature(row) for row in rows if isinstance(row, dict)}
                rows.extend(row for row in bundled if signature(row) not in existing)
                if kind == 'effect': rows.sort(key=lambda row: row.get('label') != '直接成为恋人')
            state = read_json(safe_path(project.path, 'StudentAgeStudio/editor-state.json'), {})
            premises = state.get('premises', {}) if isinstance(state, dict) else {}
            for entry in named_entries(premises):
                row = entry['rows'][0]
                commands['condition'].insert(0, {'label': entry['title'], 'template': row,
                                               'match': dict(enumerate(row)), 'parameters': []})
            return {"commands": commands}

    def table(self, project_id, requested, *, _reference_revision=None):
        with self.lock:
            project = self.project(project_id)
            name = self.table_name(requested)
            revision = _reference_revision if _reference_revision is not None else self.revision(project)
            local = read_json(safe_path(project.path, "Cfgs/zh-cn/" + name + ".json"), {})
            inherited = self.catalog_rows(name)
            import plugin_mode
            if name in ('MinigameCfg','MinigameActionCfg'):
                games,stages,_=plugin_mode.references(project,sys.modules[__name__])
                inherited={**(games if name=='MinigameCfg' else stages),**inherited}
            if name == 'MinigameActionCfg' and not self.catalog_rows(name):
                from character_rules import native_rules
                inherited = {**native_rules(self.game).get(name, {}), **inherited}
            warnings_list = []
            if isinstance(local, dict):
                for key, row in local.items():
                    if valid_id(key) and isinstance(row, dict) and row.get("id") != int(key):
                        row["id"] = int(key)
                        warnings_list.append(name + " #" + key + " 已在编辑副本中按表键修复编号。")
            validate_map(local, name, allow_zero=True)
            rows = dict(inherited) if _reference_revision is not None else clone(inherited)  # references are only read
            rows.update(local)
            if project.original_mode: rows = original_mode.visible_rows(self, project, name, local, warnings_list)
            if name == "TalkCfg":
                markers = tombstones(read_json(safe_path(project.path, "StudentAgeStudio/deleted-talks.json"), {}), local)
                for key in markers:
                    rows.pop(key, None)
            if _reference_revision is None and revision != self.revision(project):
                raise ApiError("读取时配置发生变化，请重新载入。", 409, "conflict")
            if _reference_revision is not None:
                local_ids=list(rows) if project.original_mode else [key for key in local if key in rows]
                if name == "PersonCfg":
                    for ident in read_json(project.path/"StudentAgeStudio/goal-images.json", {}):rows.pop(ident,None)
                return {"rows":plugin_mode.visible(project,sys.modules[__name__],name,rows),"localIds":local_ids}
            local_rows = clone(rows) if project.original_mode else {key: clone(rows[key]) for key in local if key in rows}
            if name == "PersonCfg":
                for ident in read_json(project.path/"StudentAgeStudio/goal-images.json", {}): rows.pop(ident, None)
            return {"project": project.public(), "name": name, "rows": plugin_mode.visible(project,sys.modules[__name__],name,rows), "referenceRows": plugin_mode.visible(project,sys.modules[__name__],name,clone(inherited)), "localRows": local_rows, "localIds": list(local_rows), "schema": self.table_schema(name, rows), "revision": revision, "warnings": warnings_list}

    def validate_fields(self, name, rows, previous):
        # Work in progress is saveable; these editors do not gate on completeness.
        if name in gameplay_features.NAMES:
            for key, row in rows.items():
                for issue in gameplay_features.love_issues(name, row):
                    with save_review.checking(ApiError, name + " 编号 " + key):
                        raise ApiError(issue)
            return
        fields = self.table_schema(name).get("fields", [])
        for key, row in rows.items():
            original = previous.get(key, {})
            for field in fields:
                with save_review.checking(ApiError, name + " 编号 " + key):
                    if not isinstance(field, dict) or not field.get("name"):
                        continue
                    prop = field["name"]
                    if prop not in row:
                        if key not in previous and field.get("required") and field.get("default") is None:
                            raise ApiError(name + " 缺少必填字段 " + str(field.get("label", prop)) + "。")
                        continue
                    if prop in original and row[prop] == original[prop]:
                        continue
                    value = row[prop]
                    if value is None:
                        if field.get("required"):
                            raise ApiError(name + " 的 " + str(field.get("label", prop)) + " 不能为空。")
                        continue
                    kind = str(field.get("type", "")).lower().replace("system.", "")
                    invalid = False
                    if kind in {"int", "int32", "integer"}:
                        invalid = isinstance(value, bool) or not isinstance(value, int) or value < -2147483648 or value > 2147483647
                    elif kind in {"long", "int64"}:
                        invalid = isinstance(value, bool) or not isinstance(value, int) or value < -9223372036854775808 or value > 9223372036854775807
                    elif kind in {"float", "single", "double", "decimal", "number"}:
                        invalid = isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value)
                    elif kind in {"bool", "boolean"}:
                        invalid = not isinstance(value, bool)
                    elif kind == "string":
                        invalid = not isinstance(value, str)
                    elif kind in {"array", "list"} or kind.startswith("list<") or kind.endswith("[]"):
                        invalid = not isinstance(value, list)
                        if not invalid and (kind.startswith("list<") or kind.endswith("[]")):
                            from native_character import valid_value
                            invalid = not valid_value(value, kind)
                    elif kind in {"object", "dictionary"} or kind.startswith("dictionary<"):
                        invalid = not isinstance(value, dict)
                    if invalid:
                        raise ApiError(name + " 编号 " + key + " 的 " + str(field.get("label", prop)) + " 数据类型不正确。" + ("班级请填写数字编号，例如三班填 3。" if name == "PersonGrowCfg" and prop == "className" else ""))


    def deletion_references(self, project, target, removed, proposed, proposed_maps=None, limit=12):
        """Return source locations using native range metadata plus non-scalar cinematic references."""
        if not removed:
            return []
        catalog = self.catalog()
        local_files = self.cfg_table_files(project)
        sources = set(filename[:-5] for filename in local_files)
        if isinstance(catalog.get("schemas"), dict):
            sources.update(catalog["schemas"])
        sources.update(name.removesuffix(".json") for name in proposed_maps or ())
        extra = self.record_ids.orders()
        results = []
        gone = {int(k) for k in map(str, removed) if re.fullmatch(r"-?\d+", k) and str(int(k)) == k}
        ordered = target in references.commanded(extra)

        def contains(value):
            if type(value) in (int, float):
                return value in gone
            return type(value) is list and any(contains(item) for item in value)

        def commanded(kind, rows):
            for row in rows if type(rows) is list else ():
                # Most of them do not hold the number at all, so ask what a number stands for only when it is there.
                if type(row) is not list or not any(type(v) in (int, float) and abs(v) < 1e15 and int(v) in gone for v in row):
                    continue
                for place, table in references.named(kind, row, extra[kind].get(row[0], ()) if isinstance(row[0], (int, float)) else ()):
                    if table == target and type(row[place]) in (int, float) and int(row[place]) in gone:
                        return True
            return False
        if target == "AudioCfg" and removed:
            cues = self.audio_cues(project)
            for ident, entries in (cues.get("sfx", {}).items() if isinstance(cues.get("sfx", {}), dict) else []):
                if not isinstance(entries, list): continue
                if any(isinstance(entry, dict) and str(entry.get("audioId")) in removed for entry in entries):
                    results.append("对话 #" + ident + " · 音效")
            for group in cues.get("bgm", []) if isinstance(cues.get("bgm", []), list) else []:
                if isinstance(group, dict) and str(group.get("audioId")) in removed:
                    lines = group.get("talkIds") if isinstance(group.get("talkIds"), list) else []
                    results.append("背景音乐" + (f"（对话 {lines[0]}" + (f" 起共 {len(lines)} 句" if len(lines) > 1 else "") + "）" if lines else ""))
        stamp = self.table_stamp()
        for source in sorted(sources):  # the first dozen is reported: always the same dozen
            if not re.fullmatch(r"[A-Za-z][A-Za-z0-9_]*Cfg", source):
                continue
            direct, pairs, orders, screened = self._reference_plan(stamp, source, target)
            if not ordered: orders = ()
            if not (direct or pairs or orders or screened):
                continue
            base = self.catalog_rows(source, catalog)  # only searched, never edited
            local = proposed if source == target else (proposed_maps.get(source + ".json", {}) if proposed_maps is not None
                     else read_json(local_files[source + ".json"], {}) if source + ".json" in local_files else {})
            if not isinstance(local, dict): local = {}
            for ident, row in itertools.chain(((k, local.get(k, r)) for k, r in base.items()), ((k, r) for k, r in local.items() if k not in base) if base else local.items()):
                if not isinstance(row, dict):
                    continue
                for field, fixed in direct:
                    value = row.get(field)
                    if value and contains(value) and (fixed or target in (references.points(source, field, row) or ([target] if fixed is None else []))):
                        results.append(source + " #" + str(ident) + " · " + field)
                for field, places in pairs:
                    value = row.get(field)
                    if value and any(isinstance(pair, list) and any(len(pair) > n and contains(pair[n]) for n in places) for pair in (value if isinstance(value, list) else [])):
                        results.append(source + " #" + str(ident) + " · " + field)
                for field, kind in orders:
                    value = row.get(field)
                    if value and commanded(kind, value):
                        results.append(source + " #" + str(ident) + " · " + field)
                if screened and row.get("screenEffect") and any(table == target and contains(row["screenEffect"][n]) for n, table in references.screen(row["screenEffect"])):
                    results.append(source + " #" + str(ident) + " · screenEffect")
                if len(results) >= limit:
                    return results
        return results

    def _reference_plan(self, stamp, source, target):
        """Where a row of `source` can name a record of `target`: (fields, lists of small lists, conditions and effects, whether
        its screen effect counts). A field is fixed unless what it points at depends on the row; None: the row may leave it open."""
        found = self._reference_plans.get((stamp, source, target))
        if found is None:
            if len(self._reference_plans) > 20000: self._reference_plans.clear()
            fields = [f for f in self.table_schema(source).get("fields", []) if isinstance(f, dict) and f.get("name")]
            orders = references.commands(fields)
            pairs = {f["name"]: places for f in fields for places in [[place for place, table in references.PAIRS.get(source, {}).get(f["name"], ()) if table == target] + [item["index"] for item in f.get("itemFields") or [] if target in references.tables((item.get("range") or {}).get("table"))]] if places}
            declared = [f["name"] for f in fields if f["name"] not in orders and f["name"] not in pairs and target in references.tables((f.get("range") or {}).get("table"))]
            direct = []
            for field in dict.fromkeys([*references.POINTS.get(source, {}), *declared]):
                if source == "EvtCfg" and field == "npc":  # a person, an item or a state, depending on the kind of the event
                    direct.append((field, None if field in declared else False))
                elif target in (references.points(source, field) or ([target] if field in declared else [])):
                    direct.append((field, True))
            found = self._reference_plans[(stamp, source, target)] = (direct, list(pairs.items()), list(orders.items()), source == "TalkCfg")
        return found

    def workshop_person_faces(self, project, incoming, previous, removed):
        """Let an edited static portrait replace only its existing default-expression override."""
        relative = "Cfgs/zh-cn/ModFaceCfg.json"
        local = read_json(safe_path(project.path, relative), {})
        revised = clone(local)
        all_faces = {**self.catalog_rows("ModFaceCfg"), **local}
        for ident, row in incoming.items():
            before = previous.get(ident, {})
            for url_field, model_field, icon_field in (("url", "l2d", "icon_xx"), ("url2", "l2d2", "icon")):
                if row.get(model_field) or url_field not in row:
                    continue
                urls, old_urls = row.get(url_field) or [], before.get(url_field) or []
                # For NPCs the native full portrait uses the first URL. Extra entries
                # are not a clothing index and must not alter other default faces.
                current, old_url = urls[0] if urls else "", old_urls[0] if old_urls else ""
                face_id = str(int(ident) * 1000)
                if current == old_url or face_id not in all_faces:
                    continue
                face = clone(revised.get(face_id, all_faces[face_id]))
                if face.get(icon_field):
                    face[icon_field] = ""
                    revised[face_id] = face
        revised = {key: row for key, row in revised.items() if not valid_id(key) or str(int(key) // 1000) not in removed}
        return {relative: json_bytes(revised)} if revised != local else {}

    def workshop_social_changes(self, project, name, incoming, previous, removed):
        """Validate game-required links and save new/deleted comments with their local owners."""
        if name not in {"KZoneContentCfg", "KZoneCommentCfg"}:
            return {}
        def local(table):
            return read_json(safe_path(project.path, "Cfgs/zh-cn/" + table + ".json"), {})
        people = {**self.catalog_rows("PersonCfg"), **local("PersonCfg")}
        post_local, comment_local = local("KZoneContentCfg"), local("KZoneCommentCfg")
        post_revised = clone(post_local)
        promoted = {}
        if name == "KZoneCommentCfg" and removed:
            for ident in removed:
                parent = previous[ident]
                for child in (parent.get("comments") or []) if isinstance(parent.get("comments") or [], list) else []:
                    if isinstance(child, list) and child and str(child[0]) in incoming:
                        promoted[str(child[0])] = False
                for child in (parent.get("options") or []) if isinstance(parent.get("options") or [], list) else []:
                    if str(child) in incoming:
                        promoted[str(child)] = True
            for ident, row in incoming.items():
                if str(row.get("parent")) in removed:
                    promoted.setdefault(ident, False)
            for row in list(post_revised.values()) + list(incoming.values()):
                for field in ("comments", "options"):
                    if isinstance(row.get(field), list):
                        row[field] = [entry for entry in row[field] if str(entry[0] if isinstance(entry, list) and entry else entry) not in removed]
                if str(row.get("parent")) in removed:
                    row["parent"] = 0
        posts = {**self.catalog_rows("KZoneContentCfg"), **(incoming if name == "KZoneContentCfg" else post_local)}
        comments = {**self.catalog_rows("KZoneCommentCfg"), **(incoming if name == "KZoneCommentCfg" else comment_local)}
        def known(value, rows):
            return isinstance(value, int) and not isinstance(value, bool) and str(value) in rows
        for ident, row in incoming.items():
            if row == previous.get(ident):
                continue
            owner = int(ident) if name == "KZoneContentCfg" else int(ident) // 100
            if name == 'KZoneCommentCfg' and str(owner) not in posts:
                raise DraftConfigurationError('评论需要关联已有动态。')
            if name == "KZoneCommentCfg":
                roles = row.get("roles")
                if roles != previous.get(ident, {}).get('roles') and (not isinstance(roles, list) or not roles or not known(roles[0], people) or any(role != -1 and not known(role, people) for role in roles[1:])):
                    raise DraftConfigurationError("请为评论选择至少一个有效人物。")
                parent = row.get("parent", 0)
                if parent and (not known(parent, comments) or parent // 100 != owner or parent == int(ident)):
                    raise DraftConfigurationError("回复的上级评论必须属于同一条动态，且不能是当前评论。")
            elif row.get("role") != previous.get(ident, {}).get("role") and not known(row.get("role"), people):
                raise DraftConfigurationError("请为动态选择有效的发布人物。")
            for field, target in (("thumbs", people), ("comments", comments)):
                if not isinstance(row.get(field) or [], list):
                    raise DraftConfigurationError('点赞或评论设置必须是列表。')
                for entry in row.get(field) or []:
                    if not isinstance(entry, list) or not entry or not known(entry[0], target):
                        raise DraftConfigurationError("点赞或评论中有未选择的项目，请选择人物/评论或删除空行。")
                    if field == "comments" and entry[0] // 100 != owner:
                        raise DraftConfigurationError("请使用属于当前动态的评论。")
            if not isinstance(row.get('options') or [], list):
                raise DraftConfigurationError('可选回复必须是列表。')
            for option in row.get("options") or []:
                if not known(option, comments) or option // 100 != owner:
                    raise DraftConfigurationError("可选回复必须属于当前动态。")
        changes = {}
        if name == "KZoneContentCfg" and removed:
            kept = {key: row for key, row in comment_local.items() if str(int(key) // 100) not in removed}
            if kept != comment_local:
                changes["Cfgs/zh-cn/KZoneCommentCfg.json"] = json_bytes(kept)
        if name == "KZoneCommentCfg":
            for ident in (set(incoming) - set(previous)) | set(promoted):
                row = incoming[ident]
                parent = str(row.get("parent", 0))
                if parent != "0":
                    if parent not in incoming:
                        incoming[parent] = clone(comments[parent])
                    owner = incoming[parent]
                else:
                    post_id = str(int(ident) // 100)
                    if post_id not in post_revised:
                        post_revised[post_id] = clone(posts[post_id])
                    owner = post_revised[post_id]
                links = owner.get("comments") or []
                if not isinstance(links, list) or not isinstance(owner.get('options') or [], list):
                    raise DraftConfigurationError('所属动态的评论或可选回复列表尚未完成。')
                # A selectable reply must stay selectable; do not also publish it immediately.
                if int(ident) not in (owner.get("options") or []) and not any(isinstance(entry, list) and entry and entry[0] == int(ident) for entry in links):
                    if promoted.get(ident):
                        owner["options"] = (owner.get("options") or []) + [int(ident)]
                    else:
                        owner["comments"] = links + [[int(ident), 0]]
            if post_revised != post_local:
                changes["Cfgs/zh-cn/KZoneContentCfg.json"] = json_bytes(post_revised)
        return changes

    def table_save(self, payload):
        with self.lock:
            project = self.project(payload.get("projectId"), writable=True)
            name = self.table_name(payload.get("name"))
            revision = self.revision(project)
            save_review.revision(payload, revision, ApiError, '配置已被其他窗口或游戏修改，请重新载入。')
            old = read_json(safe_path(project.path, "Cfgs/zh-cn/" + name + ".json"), {})
            inherited = self.catalog_rows(name)
            incoming = validate_map(payload.get("rows"), name, allow_zero="0" in old or "0" in inherited)
            incoming, condition_notes = native_submission_rows(incoming, name)
            incoming = self.preserve_editing_rows(project, name, incoming)
            previous = {**inherited, **old}
            self.validate_fields(name, incoming, previous)
            scope = payload.get("scope", "merged")
            if scope not in {"local", "merged"}:
                raise ApiError("编辑范围无效。")
            if scope == "local" and name == "TalkCfg" and payload.get("externalDialogues"):
                doc = self.load(project.id)
                owners = doc.get("talkOwners", {})
                for ident in set(old) | set(incoming):
                    if owners.get(ident) and incoming.get(ident) != old.get(ident):
                        save_review.warn(ApiError, "事件所属对话请在剧情编辑中修改。", 409)
                removed = set(old) - set(incoming)
                try: references = self.deletion_references(project, name, removed, {**inherited, **incoming}) if removed else []
                except ApiError: references = []
                result = self.save({'projectId':project.id, 'revision':revision,
                                    'talks':{**inherited, **incoming}, 'deletedIds':[int(k) for k in removed], '_fullCatalogTable':'TalkCfg'})
                result.setdefault('warnings', []).extend(condition_notes)
                if references: result.setdefault('warnings', []).append("已删除仍被引用的对话，以下位置需要自行调整：" + "；".join(references))
                return result
            if scope == "local" and name == 'EvtCfg':
                return self.save({'projectId':project.id, 'revision':revision, 'events':{**inherited, **incoming}})
            if scope == "local":
                created_ids = set(incoming) - set(previous)
                if name in {"PersonGrowCfg", "KZoneProfileCfg"} and created_ids:
                    people = {**self.catalog_rows("PersonCfg"), **read_json(safe_path(project.path, "Cfgs/zh-cn/PersonCfg.json"), {})}
                    if any(key not in people for key in created_ids):
                        save_review.warn(ApiError, "成长设置和企鹅个人档需要关联已有的人物，请先选择人物。")
                if name == "KZoneCommentCfg" and created_ids:
                    posts = {**self.catalog_rows("KZoneContentCfg"), **read_json(safe_path(project.path, "Cfgs/zh-cn/KZoneContentCfg.json"), {})}
                    if any(str(int(key) // 100) not in posts or int(key) % 100 == 0 for key in created_ids):
                        save_review.warn(ApiError, "企鹅评论编号需要关联所属动态，请先选择动态再添加评论。")
                if name in {"TalkCfg", "OptionCfg"}:
                    raise ApiError("请通过剧情编辑管理对话和选项，以保留剧情连接。")
                # Omitted vanilla records were never part of the editing list. Removing a local
                # override restores its vanilla row; only missing custom IDs are actual deletions.
                removed = set(old) - set(incoming) - set(inherited)
                social_incoming = clone(incoming) if name in {'KZoneContentCfg', 'KZoneCommentCfg'} else incoming
                try:
                    linked_changes = self.workshop_social_changes(project, name, social_incoming, previous, removed)
                except DraftConfigurationError as error:
                    issue = '动态草稿已保存，未完成的关联沿用原有配置：' + error.message
                    condition_notes.append(issue); save_review.note(issue); linked_changes = {}
                else:
                    incoming = social_incoming
                proposed = {**inherited, **incoming}
                references = [] if name == "KZoneCommentCfg" else self.deletion_references(project, name, removed, proposed)
                if references:
                    save_review.warn(ApiError, "以下位置仍引用被删除的内容，保存后这些关联可能失效：" + "；".join(references), 409, "referenced")
                revised = {key: {**old.get(key, {}), **clone(row)} for key, row in incoming.items()}
                changes = {"Cfgs/zh-cn/" + name + ".json": json_bytes(revised)}
                changes.update(linked_changes)
                if name == "PersonCfg":
                    changes.update(self.workshop_person_faces(project, revised, previous, removed))
                if name == "PersonCfg" and removed:
                    for child in ("PersonGrowCfg",):
                        relative = "Cfgs/zh-cn/" + child + ".json"
                        path = safe_path(project.path, relative)
                        children = read_json(path, {})
                        kept = {key: row for key, row in children.items() if not valid_id(key) or str(int(key) if child == "PersonGrowCfg" else int(key) // 1000) not in removed}
                        if kept != children:
                            changes[relative] = json_bytes(kept)
                backup = self.commit(project, changes, revision)
                return {"ok": True, "revision": self.revision(project), "backup": backup, "scope": "local", "rows": self.editing_rows(project, name),
                        "updatedTables": [Path(path).stem for path in changes], "warnings": condition_notes + list(getattr(self, 'commit_warnings', []))}
            removed = set(previous) - set(incoming)
            if name != "TalkCfg" and removed.intersection(inherited):
                issue = "原版配置不能通过删除本地行停用，保存后仍会继承原版记录。"
                condition_notes.append(issue); save_review.note(issue)
            if name not in {"TalkCfg", "OptionCfg"}:
                references = self.deletion_references(project, name, removed, incoming)
                if references:
                    issue = "已删除仍被引用的配置，以下关联需要自行调整：" + "；".join(references)
                    condition_notes.append(issue); save_review.note(issue)
            alias = next((key for key, filename in TABLES.items() if filename == name + ".json"), None)
            if alias:
                request = {"projectId": project.id, "revision": revision, alias: incoming, "_fullCatalogTable": name}
                for key in ("deletedIds", "replacements", "order", "branchFolders"):
                    if key in payload:
                        request[key] = payload[key]
                if name == 'TalkCfg': request['deletedIds'] = sorted(set(request.get('deletedIds', [])) | {int(k) for k in removed})
                result = self.save(request)
                result.setdefault('warnings', []).extend(condition_notes)
                return result
            revised = {}
            for key, row in incoming.items():
                if key not in old and inherited.get(key) == row:
                    continue
                revised[key] = {**old.get(key, {}), **clone(row)}
            backup = self.commit(project, {"Cfgs/zh-cn/" + name + ".json": json_bytes(revised)}, revision)
            return {"ok": True, "revision": self.revision(project), "backup": backup, "warnings": condition_notes + list(getattr(self, 'commit_warnings', []))}

    def manifest(self, project_id):
        with self.lock:
            project = self.project(project_id)
            manifest = read_json(safe_path(project.path, "manifest.json"), {})
            return {"project": project.public(), "manifest": manifest, "publishedFileId": workshop_publish.published_id(project, manifest), "revision": self.revision(project)}

    def manifest_save(self, payload):
        with self.lock:
            project = self.project(payload.get("projectId"), writable=True)
            revision = self.revision(project)
            save_review.revision(payload, revision, ApiError, '模组说明已发生变化，请重新载入。')
            original = read_json(safe_path(project.path, "manifest.json"), {})
            incoming = payload.get("manifest")
            if not isinstance(incoming, dict):
                raise ApiError("模组说明必须为对象。")
            def merge(old, new):
                result = clone(old)
                for key, value in new.items():
                    if key.lower().replace("_", "") in {"apikey", "authorization", "password", "secret", "accesstoken"}:
                        raise ApiError("模组说明不接受密钥或认证字段。")
                    result[key] = merge(old.get(key, {}), value) if isinstance(value, dict) and isinstance(old.get(key, {}), dict) else clone(value)
                return result
            merged = merge(original, incoming)  # looks for keys that do not belong here
            revised = clone(incoming) if payload.get('whole') else merged
            old_meta = original.get("metadata") or {}
            metadata = revised.get("metadata") or {}
            if not isinstance(metadata, dict):
                raise ApiError("发布信息必须为对象。")
            if metadata.get("packageId", project.package) != old_meta.get("packageId", project.package):
                save_review.warn(ApiError, "修改包标识可能让已有素材路径失效。")
            if metadata.get("id", 0) != old_meta.get("id", 0):
                save_review.warn(ApiError, "修改工坊发布编号可能让后续更新关联到其他作品。")
            revised["title"] = display_name(revised.get("title"), project.name)
            if revised.get("description") is not None and (not isinstance(revised["description"], str) or len(revised["description"]) > 20000):
                save_review.warn(ApiError, "模组说明最多 20000 个字符。")
            for field in ("tags", "dependencies"):
                if revised.get(field) is not None and not isinstance(revised[field], list):
                    raise ApiError(("标签" if field == "tags" else "前置模组") + "的格式无效。")
            changes = {"manifest.json": json_bytes(revised)}
            repaired_assets = 0
            new_package = str(metadata.get("packageId") or project.path.name)
            if new_package != project.package:
                if new_package in {'.', '..'} or any(c in new_package for c in '/\\') or any(ord(c) < 32 for c in new_package):
                    raise ApiError('包标识不能包含路径分隔符、控制字符或使用点目录。')
                from asset_package_repair import FIELDS, rewrite, existing_asset
                for relative, path in self.json_document_files(project).items():
                    if not relative.startswith('Cfgs/') or path.name not in FIELDS: continue
                    if path.stat().st_size > self.JSON_SOURCE_LIMIT:
                        raise ApiError('素材配置过大，无法安全同步包标识；请保留原包标识。')
                    try:
                        patched, count = rewrite(path.read_bytes(), path.name, new_package,
                            lambda name: existing_asset(self, project, name), old_package=project.package)
                    except (ValueError, UnicodeError) as error:
                        raise ApiError('无法安全同步素材包标识，请先修复配置文件：' + relative) from error
                    if patched is not None:
                        changes[relative] = patched
                        repaired_assets += count
            backup = self.commit(project, changes, revision)
            return {"ok": True, "revision": self.revision(project), "backup": backup, "manifest": revised,
                    "assetPathsRepaired": repaired_assets, "project": self.project(project.id).public()}

    def audio_cues(self, project, talks=None):
        data = read_json(safe_path(project.path, "StudentAgeStudio/audio-cues.json"), {})
        if not isinstance(data, dict):
            # The raw valid-JSON draft remains on disk; consumers get a usable
            # empty view plus its original value, rather than losing the draft.
            return {'version': 1, 'sfx': {}, 'bgm': [], 'unfinishedDraft': clone(data)}
        from native_audio import reconcile
        return reconcile({"version": 1, "sfx": {}, "bgm": [], **data},
                         talks if talks is not None else read_json(safe_path(project.path, "Cfgs/zh-cn/TalkCfg.json"), {}))

    JSON_SOURCE_LIMIT = 16 * 1024 * 1024

    def json_document_files(self, project):
        """All mod config JSON, including unsupported tables and other locales.

        Excludes resources, caches, editor history and backups; never follows links.
        """
        files = {}
        roots = [safe_path(project.path, 'Cfgs')]
        candidates = list(project.path.glob('*.json'))
        for root in roots:
            if not root.is_dir() or root.is_symlink(): continue
            for base, directories, names in os.walk(root, followlinks=False):
                base = Path(base)
                directories[:] = [name for name in directories if not (base/name).is_symlink()]
                candidates.extend(base/name for name in names if name.lower().endswith('.json'))
        root_resolved = project.path.resolve()
        for path in sorted(candidates):
            if path.is_symlink() or not path.is_file() or not inside(path, project.path, root_resolved): continue
            files[path.relative_to(project.path).as_posix()] = path
        return files

    def json_files(self, project_id):
        project = self.project(project_id)
        files = [{'path':relative,'name':relative,'size':path.stat().st_size,'table':path.stem,'config':relative.startswith('Cfgs/')}
                 for relative,path in self.json_document_files(project).items()]
        return {'files':files,'revision':self.revision(project),'readOnly':project.readonly}

    def json_source(self, payload):
        project = self.project(payload.get("projectId"))
        relative = str(payload.get("path") or "").replace("\\", "/")
        path = safe_path(project.path, relative)
        if not path.is_file() or path.suffix.lower() != ".json" or path.is_symlink():
            raise ApiError("未找到该 JSON 文件。", 404)
        if path.stat().st_size > self.JSON_SOURCE_LIMIT:
            raise ApiError("文件超过 16 MB，请用外部编辑器打开。", 413)
        data = path.read_bytes()
        bom = data.startswith(b"\xef\xbb\xbf")
        try:
            text = data.decode("utf-8-sig")
        except UnicodeDecodeError:
            text = data.decode("utf-8", errors="replace")
        return {"path": relative, "text": text, "bom": bom, "size": len(data), "revision": self.revision(project),
                "readOnly": project.readonly, "analysis": analyze_json_text(text)}

    def json_save(self, payload):
        with self.lock:
            project = self.project(payload.get("projectId"), writable=True)
            save_review.revision(payload, self.revision(project), ApiError, "文件已被其他窗口修改；JSON 原文保存会完整替换这个文件。")
            relative = str(payload.get("path") or "").replace("\\", "/")
            path = safe_path(project.path, relative)
            create = bool(payload.get("create")) and not path.exists() and bool(re.fullmatch(r"Cfgs/zh-cn/[A-Za-z][A-Za-z0-9_]*Cfg\.json", relative))
            if (not path.is_file() and not create) or path.suffix.lower() != ".json" or path.is_symlink():
                raise ApiError("未找到该 JSON 文件。", 404)
            text = payload.get("text")
            if not isinstance(text, str) or len(text.encode("utf-8")) > self.JSON_SOURCE_LIMIT:
                raise ApiError("文本无效或超过 16 MB。", 413)
            if text.startswith("\ufeff"):
                text = text[1:]
            analysis = analyze_json_text(text)
            if not analysis["valid"] and not payload.get("force"):
                raise ApiError("JSON 仍有语法错误，请先修复或选择仍然保存。", 422, "json_invalid")
            data = (b"\xef\xbb\xbf" if payload.get("bom") else b"") + text.encode("utf-8")
            backup = self.commit(project, {relative: data}, payload.get("revision"), raw=True)
            return {"ok": True, "path": relative, "revision": self.revision(project), "backup": backup, "analysis": analysis}

    def audio_files(self, project_id):
        project = self.project(project_id)
        root = safe_path(project.path, "Audios")
        files = []
        if root.is_dir():
            for base, directories, filenames in os.walk(root, followlinks=False):
                base = Path(base)
                directories[:] = [name for name in directories if not (base / name).is_symlink()]
                for name in filenames:
                    path = base / name
                    if path.is_symlink() or not inside(path, project.path) or path.suffix.lower() not in {".mp3", ".wav", ".ogg", ".flac", ".m4a", ".aac"}:
                        continue
                    relative = str(path.relative_to(project.path)).replace("\\", "/")
                    files.append({"path": relative, "name": path.name, "size": path.stat().st_size,
                                  "url": "Mods\\" + project.package + "\\" + relative.replace("/", "\\")})
                    if len(files) >= 10000:
                        break
                if len(files) >= 10000:
                    break
        local = read_json(safe_path(project.path, "Cfgs/zh-cn/AudioCfg.json"), {})
        preview_data = read_json(safe_path(project.path, 'StudentAgeStudio/audio-imports.json'), {})
        previews = preview_data.get('previews', {}) if isinstance(preview_data, dict) else {}
        if not isinstance(previews, dict): previews = {}
        rows = {**self.catalog_rows("AudioCfg"), **local}
        metadata = self.catalog().get("audioMetadata", {})
        audios = []
        # One project and one catalog for the whole list: looking both up again for each of the hundreds of rows
        # cost ~90k disk lookups, which stalled the editor while the game cache was being written.
        with self.catalog_scope():
            known = self.known_sounds(project)
            for ident, row in rows.items():
                if not isinstance(row, dict): continue
                resource = str(row.get("url") or "")
                available = known(resource)
                if available is None:
                    try:
                        self.project_asset(project, resource); available = True
                    except ApiError:
                        available = False
                info = metadata.get(resource.replace("\\", "/").lower(), {})
                preview_path = resource
                preview = previews.get(ident) if ident in local else None
                if isinstance(preview, dict):
                    native = 'Mods/' + project.package + '/' + str(preview.get('native') or '')
                    candidate = preview.get('path')
                    if (resource.replace('\\', '/').casefold() == native.casefold()
                            and isinstance(candidate, str) and candidate.lower().endswith('.m4a')):
                        try:
                            self.project_asset(project, candidate)
                            preview_path = candidate
                        except ApiError:
                            pass  # The game-compatible file remains usable if a preview was moved.
                audios.append({"id": int(ident), "name": row.get("name") or resource or ("声音 " + ident), "type": row.get("type", 1),
                               "url": resource, "assetPath": preview_path, "available": available, "source": "local" if ident in local else "game",
                               "volume": row.get("volumn") or 1, "group": row.get("group") or [], "disable": row.get("disable") or 0, **info})
        return {"files": sorted(files, key=lambda item: item["path"]), "audios": audios,
                "audioCues": self.audio_cues(project), "revision": self.revision(project)}

    def known_sounds(self, project):
        """available(resource) from two folder listings: True or False, None when only a closer look can tell."""
        names = self.catalog().get("audioMap", {})
        names = names if isinstance(names, dict) else {}
        def listed(folder):
            try:
                with os.scandir(folder) as entries: return {entry.name for entry in entries}
            except OSError: return set()
        have, tops = listed(game_cache(self.game) / 'audio-cache'), {name.casefold() for name in listed(project.path)}
        def available(resource):
            text = resource.replace("\\", "/")
            if not text or text.lower().startswith('mods/'): return None
            exported = names.get(text) or names.get(text.lower())
            if exported:
                folder, _, name = str(exported).replace("\\", "/").rpartition('/')
                return name in have if folder.rsplit('/', 1)[-1] == 'audio-cache' else None
            # Not extracted: only a file of the same name inside the mod could stand in for it.
            first, slash, _ = text.partition('/')
            return False if slash and first.casefold() not in tops and text not in self.catalog().get("assetMap", {}) and text.lower() not in self.catalog().get("assetMap", {}) else None
        return available

    _audio_digests = {}

    def find_imported_audio(self, project, table, raw, kind):
        """Return (id, row) of a local AudioCfg row whose file has identical bytes and type."""
        digest = None
        for ident, row in table.items():
            if not isinstance(row, dict) or row.get("type", 1) != kind:
                continue
            url = str(row.get("url") or "").replace("\\", "/")
            parts = url.split("/", 2)
            if len(parts) < 3 or parts[0].lower() != "mods" or parts[1].casefold() not in {project.package.casefold(), project.path.name.casefold()}:
                continue
            try:
                path = safe_path(project.path, parts[2])
                stat = path.stat()
            except (ApiError, OSError):
                continue
            if not path.is_file() or stat.st_size != len(raw):
                continue
            key = (str(path), stat.st_size, stat.st_mtime_ns)
            known = self._audio_digests.get(key)
            if known is None:
                try:
                    # Chunked file hash: identical digest, no full-file transient.
                    digest_file = hashlib.sha256()
                    with path.open('rb') as stream:
                        for block in iter(lambda: stream.read(1024 * 1024), b''):
                            digest_file.update(block)
                    known = digest_file.hexdigest()
                except OSError:
                    continue
                if len(self._audio_digests) > 4096:
                    # Evict oldest quarter instead of full clear to avoid
                    # recompute stampedes; hits return identical digests.
                    for old in list(self._audio_digests)[:1024]:
                        self._audio_digests.pop(old, None)
                self._audio_digests[key] = known
            if digest is None: digest = hashlib.sha256(raw).hexdigest()
            if known == digest:
                try: return int(ident), row
                except ValueError: continue
        return None

    def silent_bgm(self, payload):
        """A normal local WAV/AudioCfg asset: no runtime plugin or global mute."""
        import wave
        with self.lock, self.catalog_scope():
            project = self.project(payload.get('projectId'), writable=True)
            before = self.asset_catalog.import_snapshot(project, 'audio')
            stream = io.BytesIO()
            with wave.open(stream, 'wb') as audio:
                audio.setnchannels(1); audio.setsampwidth(2); audio.setframerate(22050)
                audio.writeframes(bytes(22050 * 2 * 2))
            result = self.audio_import({**payload, 'fileName': '静音.wav', 'name': '静音', 'type': 1,
                                        'data': base64.b64encode(stream.getvalue()).decode('ascii')})
            return {**result, 'kind': 'audio', 'imported': True, 'projectId': project.id,
                    'previousRevision': payload.get('revision'),
                    'importDelta': self.asset_catalog.import_delta(project, 'audio', before)}

    def audio_import(self, payload, *, prepared=None):
        with self.lock:
            project = self.project(payload.get("projectId"), writable=True)
            revision = self.revision(project)
            if payload.get("revision") != revision:
                raise ApiError("导入前模组已经变化，请重新载入。", 409, "conflict")
            original_path = project.path.resolve()
        raw, extension, aac = prepare_audio_import(payload) if prepared is None else prepared
        with self.lock:
            project = self.project(payload.get('projectId'), writable=True)
            if project.path.resolve() != original_path:
                raise ApiError('音频转换期间模组位置已变化，请重新导入。', 409, 'conflict')
            revision = self.revision(project)  # the sound only adds something: a story that was saved during the conversion is no reason to give it up
            table = read_json(safe_path(project.path, "Cfgs/zh-cn/AudioCfg.json"), {})
            kind = payload.get("type", 1)
            if not isinstance(kind, int) or isinstance(kind, bool) or kind < 0 or kind > 128:
                raise ApiError("音频类型无效。")
            # Selecting the same sound again reuses the row already imported into
            # this mod instead of writing another studio_ file and a new ID.
            existing = self.find_imported_audio(project, table, raw, kind)
            if existing is not None:
                ident, row = existing
                relative = str(row.get("url") or "").replace("\\", "/")
                relative = relative.split("/", 2)[2] if relative.lower().startswith("mods/") and relative.count("/") >= 2 else relative
                changes = {}
                preview = self.audio_preview_changes(project, ident, relative, aac, changes)
                backup = self.commit(project, changes, revision) if changes else None
                return {"ok": True, "id": ident, "row": row, "assetPath": preview or relative, "url": row.get("url"),
                        "revision": self.revision(project), "backup": backup, "reused": True,
                        'previewCodec': 'aac' if aac else None}
            inherited = self.catalog_rows("AudioCfg")
            occupied = set(table) | set(inherited)
            ident = self.record_ids.allocate('AudioCfg', {str(k): {} for k in occupied})
            if not valid_id(ident):
                raise ApiError("可用音频编号不足。")
            relative = "Audios/studio_" + time.strftime("%Y%m%d_%H%M%S") + "_" + secrets.token_hex(5) + extension
            resource_url = "Mods\\" + project.package + "\\" + relative.replace("/", "\\")
            row = {"id": ident, "name": display_name(payload.get("name"), Path(str(payload.get("fileName"))).stem),
                   "url": resource_url, "type": kind, "volumn": 0, "group": [], "cond": [], "disable": 0, "uiType": 0}
            table[str(ident)] = row
            changes = {relative: raw, "Cfgs/zh-cn/AudioCfg.json": json_bytes(table)}
            preview = self.audio_preview_changes(project, ident, relative, aac, changes)
            backup = self.commit(project, changes, revision)
            return {"ok": True, "id": ident, "row": row, "assetPath": preview or relative, "url": resource_url,
                    "revision": self.revision(project), "backup": backup, 'previewCodec': 'aac' if aac else None}

    def audio_preview_changes(self, project, ident, relative, aac, changes):
        if aac is None:
            return None
        metadata_path = 'StudentAgeStudio/audio-imports.json'
        staged_metadata = metadata_path in changes
        if staged_metadata:
            try:
                metadata = json.loads(changes[metadata_path])
            except (ValueError, TypeError, UnicodeError) as error:
                raise ApiError('音频预览记录无法读取，原文件已保留。', 422) from error
        else:
            metadata = read_json(safe_path(project.path, metadata_path), {'version': 1, 'previews': {}}, sound_index)
        if not isinstance(metadata, dict) or not sound_index(metadata):
            raise ApiError('音频预览记录无法读取，原文件已保留。', 422)
        relative = safe_path(project.path, relative).relative_to(project.path).as_posix()
        def identity(value):
            return str(safe_path(project.path, value).resolve()).casefold()
        native_identity = identity(relative)
        claims = {}
        for owner, row in metadata['previews'].items():
            for field in ('path', 'native'):
                value = row.get(field)
                if not isinstance(value, str) or not value:
                    continue
                try:
                    key = identity(value)
                except ApiError:
                    continue
                claims.setdefault(key, set()).add(str(owner))
        pending = {identity(path) for path in changes if path != metadata_path}
        prior = metadata['previews'].get(str(ident), {})
        preview = None
        if isinstance(prior.get('native'), str) and isinstance(prior.get('path'), str):
            try:
                owned = safe_path(project.path, prior['path'])
                key = identity(prior['path'])
                if (identity(prior['native']) == native_identity and owned.suffix.lower() == '.m4a'
                        and claims.get(key) == {str(ident)} and (key not in pending or staged_metadata)):
                    preview = owned.relative_to(project.path).as_posix()
            except ApiError:
                pass
        if preview is None:
            base = Path(relative).with_suffix('.m4a')
            for attempt in range(100):
                candidate = base if attempt == 0 else base.with_name(base.stem + '_aac_' + secrets.token_hex(12) + '.m4a')
                candidate = candidate.as_posix()
                path, key = safe_path(project.path, candidate), identity(candidate)
                if key not in claims and key not in pending and not path.exists() and not path.is_symlink():
                    preview = candidate
                    break
            if preview is None:
                raise ApiError('暂时无法分配音频预览文件名，请重试。', 409)
        metadata['previews'][str(ident)] = {**prior, 'path': preview, 'native': relative}
        changes[preview] = aac
        changes[metadata_path] = json_bytes(metadata)
        return preview

    def asset(self, project_id, requested, *, thumbnail=False):
        project = self.project(project_id)
        path = self.project_asset(project, requested)
        if thumbnail:
            from headshots import crop_face, preview_image
            return (crop_face if thumbnail == 'face' else preview_image)(path, auxiliary_cache(self.asset_catalog.settings_path.parent, 'PreviewCache'))
        return path

    def mod_image_path(self, project, requested):
        """Resolve Unity-style image names without rescanning the asset library."""
        path = safe_path(project.path, requested)
        if path.is_file(): return path
        current = project.path
        parts = Path(str(requested).replace("\\", "/")).parts
        for index, part in enumerate(parts):
            exact = safe_path(current, part)
            if exact.exists(): current = exact; continue
            if not current.is_dir(): return path
            last = index == len(parts)-1
            matches = [entry for entry in current.iterdir() if entry.name.casefold() == part.casefold() or
                       (last and not Path(part).suffix and entry.suffix.lower() in {'.png','.jpg','.jpeg','.webp'} and entry.stem.casefold() == part.casefold())]
            if len(matches) != 1: return path
            current = matches[0]
            if not inside(current, project.path): raise ApiError("文件路径不能越过模组目录。", 403)
        return current

    def project_asset(self, project, requested):
        text = str(requested or "").replace("\\", "/")
        explicit_mod = text.lower().startswith("mods/")
        if explicit_mod:
            parts = text.split("/", 2)
            if len(parts) < 3 or parts[1].casefold() not in {project.package.casefold(), project.path.name.casefold()}:
                raise ApiError("图片不属于当前模组。", 404)
            text = parts[2]
        catalog = self.catalog()
        asset_map = catalog.get("assetMap", {})
        if not isinstance(asset_map, dict): asset_map = {}
        asset_key = text if text in asset_map else text.lower()
        audio_map = catalog.get("audioMap", {})
        if not isinstance(audio_map, dict): audio_map = {}
        audio_key = text if text in audio_map else text.lower()
        if explicit_mod:
            path = self.mod_image_path(project, text)
        elif re.fullmatch(r"portrait-cache/(?:[0-9]+|0-female)-[0-9]+-[0-9]+-[0-9]+\.png", text):
            female=Path(text).stem.startswith("0-female-")
            role, grade, cloth, face = map(int, Path(text).stem.replace("0-female-","0-").split("-"))
            if str(role) not in catalog.get("persons", {}) or face not in native_cache_faces(self.game, role, grade, cloth, **({"gender":2} if female else {})):
                raise ApiError("此人物表情尚未从原版游戏读取。", 404)
            path = safe_path(game_cache(self.game), text)
            # Native frame metadata describes these exact pixels, including padding.
            # A second alpha crop changes the model origin and must not be applied.
        elif isinstance(audio_map, dict) and audio_key in audio_map:
            path = safe_path(game_cache(self.game), audio_map[audio_key])
        elif asset_key in asset_map:
            exported = str(asset_map[asset_key]).replace("\\", "/")
            if exported.startswith("StudentAgeStudio/"):
                exported = exported[len("StudentAgeStudio/"):]
            path = safe_path(game_cache(self.game), exported)
        else:
            path = self.mod_image_path(project, text)
        suffix = path.suffix.lower()
        audio = suffix in {".mp3", ".wav", ".ogg", ".flac", ".m4a", ".aac"}
        video = suffix == '.mp4'
        if not path.is_file() or suffix not in {".png", ".jpg", ".jpeg", ".webp", ".mp3", ".wav", ".ogg", ".flac", ".m4a", ".aac", ".mp4"} or path.stat().st_size > (512 if video else 256 if audio else 72) * 1024 * 1024:
            raise ApiError("图片不存在或格式不支持；游戏内置 Live2D 需要在游戏版预览。", 404)
        return path

    def import_field_image(self, payload):
        """Import a real image without registering an unrelated character, background or CG."""
        with self.lock:
            project = self.project(payload.get("projectId"), writable=True)
            revision = self.revision(project)
            if payload.get("revision") != revision:
                raise ApiError("模组已被其他窗口或游戏修改，请重新载入。", 409, "conflict")
            encoded = payload.get("data", "")
            if not isinstance(encoded, str) or len(encoded) > (MAX_IMAGE + 2) // 3 * 4 + 128:
                raise ApiError("图片超过大小限制。", 413)
            if encoded.startswith("data:"):
                if ";base64," not in encoded:
                    raise ApiError("图片编码无效。")
                encoded = encoded.split(";base64,", 1)[1]
            try:
                raw = base64.b64decode(encoded, validate=True)
            except (ValueError, TypeError):
                raise ApiError("图片编码无效。")
            converted, extension, width, height = normalize_image(raw)
            filename = "image_" + time.strftime("%Y%m%d_%H%M%S") + "_" + secrets.token_hex(7) + extension
            relative = "Textures/Workshop/" + filename
            backup = self.commit(project, {relative: converted}, revision)
            return {"ok": True, "projectId": project.id, "revision": self.revision(project), "assetPath": relative,
                    "url": "Mods\\" + project.package + "\\" + relative.replace("/", "\\"), "width": width, "height": height, "backup": backup}

    def import_video(self, payload, source):
        """Convert outside the writer lock; import only the movie, leaving table drafts alone."""
        import video_transcode
        with self.lock:
            project = self.project(payload.get('projectId'), writable=True)
            revision = self.revision(project)
            if payload.get('revision') != revision:
                raise ApiError('导入前模组已经变化，请重新载入。', 409, 'conflict')
            original_path = project.path.resolve()
        with tempfile.TemporaryDirectory(prefix='student-age-video-result-') as temporary:
            converted = Path(temporary) / 'converted.mp4'
            try:
                metadata = video_transcode.transcode(source, converted)
            except ValueError as error:
                wording.keep(error, '视频转换')
                raise ApiError(wording.told(error), 422, 'video_conversion') from error
            with self.lock:
                project = self.project(payload.get('projectId'), writable=True)
                if project.path.resolve() != original_path:
                    raise ApiError('视频转换期间模组位置已变化，请重新导入。', 409, 'conflict')
                import screen_videos
                # The movie only adds something: a story that was saved during the conversion is no reason to give it up.
                revision = payload['revision'] = self.revision(project)
                if payload.get('assetId'):
                    screen_videos.resolve_import(self, sys.modules[__name__], payload)
                return screen_videos.commit_import(self, sys.modules[__name__], project, revision,
                                                   converted.read_bytes(), metadata, payload)

    def import_image(self, payload):
        with self.lock:
            project = self.project(payload.get("projectId"), writable=True)
            revision = self.revision(project)
            if payload.get("revision") is not None and payload["revision"] != revision:
                raise ApiError("导入前模组已发生变化，请先重新载入。", 409, "conflict")
            image_limit = MAX_IMAGE
            if payload.get("data"):
                encoded = payload["data"]
                if not isinstance(encoded, str) or len(encoded) > (MAX_IMAGE + 2) // 3 * 4 + 128:
                    raise ApiError("导入图片超过 24 MB。", 413)
                if encoded.startswith("data:"):
                    encoded = encoded.split(",", 1)[-1]
                try:
                    raw = base64.b64decode(encoded, validate=True)
                except ValueError:
                    raise ApiError("图片编码无效。")
            elif payload.get("assetPath"):
                source = self.asset(project.id, payload["assetPath"])
                if not inside(source, project.path):
                    raise ApiError("请上传要导入的图片。")
                raw = source.read_bytes()
                image_limit = 72 * 1024 * 1024
            else:
                raise ApiError("请选择图片文件。")
            converted, extension, width, height = normalize_image(raw, image_limit)
            kind = normalize_kind(payload.get("kind"))
            name = display_name(payload.get("name"), {"cg": "新 CG", "portrait": "新立绘", "background": "新场景"}[kind])
            filename = "studio_" + time.strftime("%Y%m%d_%H%M%S") + "_" + secrets.token_hex(5) + extension
            relative = "Textures/" + {"cg": "CG", "portrait": "Role", "background": "Bg"}[kind] + "/" + filename
            resource_url = "Mods\\" + project.package + "\\" + relative.replace("/", "\\")
            changes = {relative: converted}
            result = {"projectId": project.id, "kind": kind, "assetPath": relative, "url": resource_url, "width": width, "height": height}
            catalog = self.catalog()

            def local_map(table):
                return read_json(safe_path(project.path, "Cfgs/zh-cn/" + TABLES[table]), {})

            if kind == "portrait":
                persons, faces = local_map("persons"), local_map("faces")
                person_id = payload.get("personId")
                if person_id is None or person_id == "":
                    occupied_persons = {**catalog.get("persons", {}), **{str(int(key) // 1000): {} for key in {**catalog.get("faces", {}), **faces} if str(key).isdigit()}}
                    person_id = self.record_ids.allocate('PersonCfg', {**occupied_persons, **persons})
                elif not valid_id(person_id) and not (person_id in (0, '0') and not isinstance(person_id, bool)
                                                       and ('0' in persons or '0' in catalog.get('persons', {}))):
                    raise ApiError("请选择已有的有效人物，或选择新建人物。")
                person_id = int(person_id)
                face, cloth = int(payload.get("faceId") or 0), int(payload.get("cloth") or 0)
                grade = int(payload.get("grade") or 1)
                if face < 0 or face > 99 or cloth < 0 or cloth > 9 or grade not in (1, 2, 3):
                    raise ApiError("表情、服装或学段编号无效。")
                face_id = person_id * 1000 + cloth * 100 + face
                if not valid_id(face_id) and not (person_id == 0 and face_id == 0):
                    raise ApiError("人物编号过大，无法创建兼容的表情编号。")
                inherited = catalog.get("persons", {}).get(str(person_id), {})
                person = clone(persons.get(str(person_id), inherited))
                if not person:
                    gender = payload.get("gender", 2)
                    if isinstance(gender, bool) or gender not in (0, 1, 2): raise ApiError("人物性别无效。")
                    person = {"id": person_id, "name": name, "gender": gender, "init": [0], "birthday": [], "url": [], "url2": [],
                              "urlParm": [0, 0, 1], "urlParm2": [0, 0, 1], "l2d": [], "l2d2": [], "l2dParm": [], "l2dParm2": [],
                              "bubbleParm": [900], "bubbleParm2": [900], "nicknames": []}
                url_field, model_field, parm_field = ("url", "l2d", "urlParm") if grade == 1 else ("url2", "l2d2", "urlParm2")
                urls = person.get(url_field) or []
                if not isinstance(urls, list):
                    urls = []
                urls = list(urls)
                while len(urls) <= cloth:
                    urls.append(resource_url)
                if face == 0 or not urls[cloth]:
                    urls[cloth] = resource_url
                person[url_field] = urls
                person[model_field] = []
                if not person.get(parm_field):
                    person[parm_field] = [0, 0, 1]
                persons[str(person_id)] = person
                face_row = clone(faces.get(str(face_id), catalog.get("faces", {}).get(str(face_id), {"id": face_id, "name": name, "icon": "", "icon_xx": "", "photobooth": None})))
                face_row["icon_xx" if grade == 1 else "icon"] = resource_url
                face_row["name"] = name
                faces[str(face_id)] = face_row
                changes["Cfgs/zh-cn/PersonCfg.json"] = json_bytes(persons)
                changes["Cfgs/zh-cn/ModFaceCfg.json"] = json_bytes(faces)
                result.update({"id": face_id, "personId": person_id, "row": face_row, "persons": {str(person_id): person}, "faces": {str(face_id): face_row}})
            else:
                table = "cgs" if kind == "cg" else "backgrounds"
                rows = local_map(table)
                reserved = {str(int(value)): {} for value in payload.get('reservedIds', []) if valid_id(value)}
                ident = self.record_ids.allocate(TABLES[table][:-5], {**rows, **reserved})
                row = ({"id": ident, "name": name, "urls": [resource_url], "group": 3, "gender": 0, "comic": [], "idx": 0, "move": [], "startTalks": []}
                       if kind == "cg" else {"id": ident, "name": name, "url": resource_url, "audio": 0, "cloth": [], "gaozhongCond": [], "gaozhongUrl": 0})
                rows[str(ident)] = row
                changes["Cfgs/zh-cn/" + TABLES[table]] = json_bytes(rows)
                result.update({"id": ident, "row": row})
                if kind == "cg" and isinstance(payload.get("_assetAssociation"), dict):
                    self.asset_catalog.add_association(changes, project, ident, payload["_assetAssociation"])
            result["backup"] = self.commit(project, changes, revision)
            result["revision"] = self.revision(project)
            return result



def prepare_audio_import(payload):
    """AAC preview and a PCM WAV for the game's WAV-only fallback decoder."""
    if payload.get('transcode') != 'aac':
        raw, extension = decode_audio(payload)
        return raw, extension, None
    extension = Path(str(payload.get('fileName') or '')).suffix.lower()
    encoded = payload.get('data')
    if extension not in {'.mp3', '.wav', '.ogg', '.flac', '.m4a', '.aac'} or not isinstance(encoded, str):
        raise ApiError('请选择 MP3、WAV、OGG、FLAC、M4A 或 AAC 音频。')
    if len(encoded) > 64 * 1024 * 1024 + 128:
        raise ApiError('上传音频不能超过 48 MB。', 413)
    if encoded.startswith('data:'):
        encoded = encoded.split(',', 1)[-1]
    try:
        raw = base64.b64decode(encoded, validate=True)
    except ValueError:
        raise ApiError('音频编码无效。')
    if not 0 < len(raw) <= 48 * 1024 * 1024:
        raise ApiError('上传音频为空或超过 48 MB。', 413)
    from audio_transcode import convert
    try:
        converted = convert(raw, extension)
    except ValueError as error:
        wording.keep(error, '音频转换')
        raise ApiError(wording.told(error), 422, 'audio_conversion') from error
    return converted['wav'], '.wav', converted['aac']


def decode_audio(payload):
    extension = Path(str(payload.get("fileName") or "")).suffix.lower()
    encoded = payload.get("data")
    if extension not in {".mp3", ".wav", ".ogg", ".flac", ".m4a", ".aac"} or not isinstance(encoded, str):
        raise ApiError("请选择 MP3、WAV、OGG、FLAC、M4A 或 AAC 音频。")
    if len(encoded) > 64 * 1024 * 1024 + 128:
        raise ApiError("上传音频不能超过 48 MB。", 413)
    if encoded.startswith("data:"):
        encoded = encoded.split(",", 1)[-1]
    try:
        raw = base64.b64decode(encoded, validate=True)
    except ValueError:
        raise ApiError("音频编码无效。")
    if not raw or len(raw) > 48 * 1024 * 1024:
        raise ApiError("上传音频为空或超过 48 MB。", 413)
    signatures = {".wav": len(raw) >= 12 and raw[:4] in (b"RIFF", b"RF64") and raw[8:12] == b"WAVE",
                  ".ogg": raw.startswith(b"OggS"), ".flac": raw.startswith(b"fLaC"),
                  ".mp3": raw.startswith(b"ID3") or len(raw) >= 4 and raw[0] == 255 and raw[1] & 224 == 224 and raw[1] & 6 != 0,
                  ".aac": len(raw) >= 4 and raw[0] == 255 and raw[1] & 246 == 240,
                  ".m4a": len(raw) >= 12 and raw[4:8] == b"ftyp"}
    if not signatures[extension]:
        raise ApiError("文件内容与音频格式不符，请使用完整的音频文件。")
    if extension in {".m4a", ".aac", ".flac"}:
        # Cache positive converter lookups; negatives re-resolve so a
        # mid-session install still takes effect. Same binary selection.
        global _afconvert_path, _ffmpeg_path
        converter = _afconvert_path
        if converter is not None and not Path(converter).is_file():
            converter, _afconvert_path = None, None
        if converter is None and _afconvert_path is None:
            found = shutil.which("afconvert")
            if found: converter, _afconvert_path = found, found
        ffmpeg = _ffmpeg_path
        if not converter and os.name == "nt":
            if ffmpeg is None or not Path(str(ffmpeg)).is_file():
                try:
                    import imageio_ffmpeg
                    ffmpeg = imageio_ffmpeg.get_ffmpeg_exe()
                    _ffmpeg_path = ffmpeg
                except ImportError: ffmpeg = None
        if not converter and not ffmpeg:
            raise ApiError("游戏不能直接读取此格式，请先转换为 WAV 或 MP3。")
        with tempfile.TemporaryDirectory(prefix="student-age-audio-") as temporary:
            source = Path(temporary) / ("source" + extension); destination = Path(temporary) / "converted.wav"
            source.write_bytes(raw)
            command = [converter, "-f", "WAVE", "-d", "LEI16", str(source), str(destination)] if converter else [ffmpeg,"-nostdin","-v","error","-i",str(source),"-acodec","pcm_s16le",str(destination)]
            process = subprocess.Popen(command, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, **process_options())
            started = time.monotonic()
            try:
                while process.poll() is None:
                    if time.monotonic() - started > 45 or destination.exists() and destination.stat().st_size > 128 * 1024 * 1024:
                        process.kill(); raise ApiError("转换后的音频过长，请剪短后重试。")
                    time.sleep(.05)
                if process.returncode != 0 or not destination.is_file(): raise ApiError("无法解码这个音频，请转换为完整 WAV 或 MP3。")
                raw = destination.read_bytes(); extension = ".wav"
            finally:
                if process.poll() is None: process.kill()
                process.wait()
    if extension == ".wav":
        import wave
        try:
            with wave.open(io.BytesIO(raw), "rb") as decoded:
                if decoded.getnchannels() <= 0 or decoded.getnframes() <= 0 or decoded.getframerate() <= 0: raise ValueError()
                # Chunked total, same `< expected` verdict as one-shot read.
                expected = decoded.getnframes() * decoded.getnchannels() * decoded.getsampwidth()
                total, remaining = 0, decoded.getnframes()
                while remaining > 0:
                    chunk = decoded.readframes(min(4096, remaining))
                    if not chunk: break
                    total += len(chunk)
                    remaining -= min(4096, remaining)
                if total < expected: raise ValueError()
        except wave.Error as error:
            if 'unknown format' not in str(error): raise ApiError("WAV 音频不完整或无法解码。")
            # Whole numbers only: what an audio program saves as 32-bit float has to be written anew for the game as well.
            from audio_transcode import convert
            try: raw = convert(raw, extension)['wav']
            except ValueError as failed:
                wording.keep(failed, '音频转换')
                raise ApiError(wording.told(failed), 422, 'audio_conversion') from failed
        except (EOFError, ValueError):
            raise ApiError("WAV 音频不完整或无法解码。")
    return raw, extension

def normalize_kind(value):
    mapping = {0: "cg", 1: "portrait", 2: "background", "0": "cg", "1": "portrait", "2": "background",
               "cg": "cg", "portrait": "portrait", "background": "background", "CG": "cg"}
    try:
        return mapping[value]
    except (KeyError, TypeError):
        raise ApiError("素材类型无效。")


def normalize_image(raw, maximum=MAX_IMAGE):
    if not raw or len(raw) > maximum:
        raise ApiError("图片为空或超过 24 MB。", 413)
    if Image is None:
        # Refuse to write an unverified header-only image. The desktop package uses the bundled Pillow runtime.
        raise ApiError("当前 Python 缺少图片解码组件 Pillow，请使用桌面应用启动。", 503)
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            with Image.open(io.BytesIO(raw)) as source:
                if source.format not in ("PNG", "JPEG", "MPO", "WEBP", "BMP", "TGA"):  # MPO: the JPEG of a telephone with a second picture behind the first
                    raise ApiError("请使用 PNG、JPEG、WebP、BMP 或 TGA 图片。")
                source.verify()
            with Image.open(io.BytesIO(raw)) as source:
                source.load()
                width, height = source.size
                bands = source.getbands()
                has_transparency = "transparency" in source.info
                turned = ImageOps.exif_transpose(source)  # a camera writes down how it was held instead of turning the picture
                width, height = turned.size
                clean = turned.convert("RGBA" if "A" in bands or has_transparency else "RGB")
                # The context manager closes the input file; close explicitly
                # to also release its decoded pixels before PNG encoding.
                source.close()
            try:
                clean.info.clear()
                output = io.BytesIO()
                clean.save(output, format="PNG")
                return output.getvalue(), ".png", width, height
            finally:
                clean.close()
    except ApiError:
        raise
    except Exception:
        raise ApiError("图片无法解码，请选择完整的 PNG、JPEG、WebP、BMP 或 TGA 文件。", 422)




class RequestWatchdog:
    """Writes requests unfinished after 20 s to slow-requests.log with the code they are stuck in,
    so a frozen editor (nothing saves, everything greyed out) can be diagnosed from a user's log."""
    LIMIT = 20

    def __init__(self, error_logs):
        self.error_logs, self.lock, self.active = error_logs, threading.Lock(), {}
        threading.Thread(target=self.watch, daemon=True).start()

    def begin(self, method, route):
        with self.lock:
            self.active[threading.get_ident()] = {'method': method, 'route': route, 'since': time.monotonic(), 'phase': '排队等待前面的请求', 'reported': False}

    def running(self):
        with self.lock:
            entry = self.active.get(threading.get_ident())
            if entry: entry['phase'] = '执行中'

    def end(self):
        with self.lock:
            self.active.pop(threading.get_ident(), None)

    def watch(self):
        import traceback
        while True:
            time.sleep(5)
            now = time.monotonic()
            with self.lock:
                late = [(ident, dict(entry)) for ident, entry in self.active.items() if not entry['reported'] and now - entry['since'] > self.LIMIT]
                for ident, _ in late: self.active[ident]['reported'] = True
            if not late: continue
            frames = sys._current_frames()
            for ident, entry in late:
                frame = frames.get(ident)
                stack = [f'{Path(f.filename).name}:{f.lineno} {f.name}' for f in traceback.extract_stack(frame)] if frame else []
                self.error_logs.stuck(entry['method'], entry['route'], entry['phase'], now - entry['since'], stack)


def current_theme(saved):
    """Follow the system unless the author picked night or day. The six earlier themes no longer exist."""
    return saved if saved in ('night', 'day') else 'auto'


class ResourceJobs:
    """Run the installed local bundle reader in a separate process, keeping the editing UI responsive."""
    def __init__(self, store, script):
        self.store, self.script = store, Path(script)
        self.audio = self.script.name == "extract_audio_assets.py"
        self.lock = threading.Lock()
        self.state = {"status": "idle", "message": "可读取已安装游戏的原版素材。", "progress": None}
        self.counts, self.on_done = None, None

    def current(self):
        """Whether everything was extracted from exactly these game files already. Only sizes and times are compared,
        so a start without news does not have to run the worker at all."""
        root, game = game_cache(self.store.game), self.store.game.resolve()
        try:
            saved = json.loads((root / ('audio-map.json' if self.audio else 'asset-map.json')).read_text(encoding='utf-8'))
            tried = saved.get('audioTried' if self.audio else 'tried') or {}
            if saved.get('audioFailures' if self.audio else 'failures') and not tried: return False
            if self.audio:
                if saved.get('scope') != 'portable-audio-v2': return False
            else:
                script = self.script.read_text(encoding='utf-8')
                scope = re.search(r"^EXTRACTION_SCOPE = '([^']+)'", script, re.M)
                kept = set(re.findall(r"'([^']+)'", (re.search(r'^KEPT_SCOPES = \{([^}]*)\}', script, re.M) or ['', ''])[1])) | ({scope[1]} if scope else set())
                if saved.get('extractionScope') not in kept: return False
            done, outputs, found = saved.get('audioBundles' if self.audio else 'bundles') or {}, saved.get('bundleOutputs') or {}, 0
            have = {'assets/' + entry.name for entry in os.scandir(root / 'assets')} if not self.audio else set()
            for folder in (game / 'StudentAge_Data/StreamingAssets/aa/StandaloneWindows64', game / 'DLC/StandaloneWindows64'):
                for path in folder.rglob('*.bundle'):
                    relative = str(path.relative_to(folder)).lower()
                    if 'audios_assets_' not in path.name if self.audio else 'textures_assets_' not in relative and 'atlas_assets_' not in relative: continue
                    key = str(path.relative_to(game))
                    if same_bundle(tried.get(key), path): found += 1; continue  # read as far as it can be
                    if not same_bundle(done.get(key), path): return False
                    if not self.audio and (key not in outputs or not have.issuperset(outputs[key])): return False
                    found += 1
            return found > 0
        except (OSError, ValueError, AttributeError, TypeError):
            return False

    def get(self):
        with self.lock:
            if self.state["status"] == "running" and self.counts:  # the maps are being rewritten: do not read them again each time
                return {**clone(self.state), **self.counts}
        catalog = self.store.catalog()
        mapping = catalog.get("audioMap" if self.audio else "assetMap", {})
        if not isinstance(mapping, dict):
            mapping = {}
        with self.lock:
            result = clone(self.state)
        counts = {"available": bool(mapping), "resourceKeys": len(mapping), "images": len(set(mapping.values())),
                  "bundles": len(catalog.get("audioBundles" if self.audio else "bundles", {})), "failures": len(catalog.get("audioFailures" if self.audio else "failures", [])),
                  "canRefresh": self.script.is_file(), "schemaAvailable": bool(catalog.get("schemas"))}
        with self.lock: self.counts = counts
        result.update(counts)
        return result

    def start(self, retry=False):
        if not self.script.is_file():
            raise ApiError("本地资源读取组件缺失，请重新安装独立版应用。", 503)
        if not self.store.game.is_dir():
            raise ApiError("未找到已安装的游戏。", 404)
        with self.lock:
            if self.state["status"] == "running":
                raise ApiError("素材正在刷新，请稍候。", 409, "busy")
            self.state = {"status": "running", "message": "正在读取本机游戏资源…", "progress": None}
        threading.Thread(target=self.run, args=(retry,), daemon=True).start()
        return self.get()

    def run(self, retry=False):
        process, timer, lock_file, printed = None, None, None, None
        timed_out = threading.Event()
        try:
            root = game_cache(self.store.game)
            root.mkdir(parents=True, exist_ok=True)
            lock_file = safe_path(root, ".audio-refresh.lock" if self.audio else ".resource-refresh.lock").open("a+b")
            try:
                lock_file_acquire(lock_file, blocking=False)
            except BlockingIOError:
                raise ApiError("另一个窗口正在刷新素材，请稍候再试。", 409)
            printed = tempfile.TemporaryFile()  # a pipe nobody reads meanwhile would fill up
            process = subprocess.Popen(quiet_command([*worker_command(self.script, self.store.game), *(['--retry'] if retry else [])]),
                                       stdout=subprocess.PIPE, stderr=printed, text=True, encoding="utf-8", **process_options(quiet=True))
            def stop_after_timeout():
                timed_out.set()
                if process.poll() is None:
                    process.kill()
            timer = threading.Timer(1200, stop_after_timeout)
            timer.daemon = True
            timer.start()
            final = None
            for line in process.stdout:
                if len(line) > 32768:
                    continue
                try:
                    value = json.loads(line)
                except ValueError:
                    continue
                if not isinstance(value, dict):
                    continue
                if "bundle" in value:
                    with self.lock:
                        self.state["progress"] = {key: value.get(key) for key in ("bundle", "total", "exported", "fraction", "item", "items")}
                        self.state["message"] = "正在读取原版素材包 " + str(value.get("bundle", "")) + " / " + str(value.get("total", "")) + "…"
                        if self.audio and value.get("items"):
                            self.state["message"] += " 音频 " + str(value.get("item",0)) + " / " + str(value["items"])
                if "resourceKeys" in value:
                    final = {key: value.get(key) for key in ("exported", "resourceKeys", "failures")}
            code = process.wait()
            if code != 0 or timed_out.is_set():
                printed.seek(max(0, printed.seek(0, 2) - 4000))
                said = printed.read().decode('utf-8', 'replace')
                cause = wording.output(said, '')
                raise ApiError("资源刷新超时，请稍后重试。" if timed_out.is_set() else "资源读取失败" + ('：' + cause if cause else '') + "。请检查游戏文件与本地素材读取组件。", 503) from RuntimeError(said)
            if final and not final.get("resourceKeys"):
                raise ApiError("没有读出可用素材，请检查游戏文件或本地解码组件后重新读取。",503)
            message = "原版音频已刷新，可试听并应用到对话。" if self.audio else "原版素材已刷新，可继续预览场景与人物。"
            if final and final.get("failures"):
                message = "部分素材已读取，仍有 " + str(final["failures"]) + " 项未能读取，可重新读取重试。"
            with self.lock:
                self.state.update(status="complete", message=message, result=final)
        except ApiError as exc:
            diagnostic = ErrorLogs().response(exc, exc.message, exc.code, '后台素材读取：' + self.script.name)
            with self.lock:
                self.state.update(status="error", message=diagnostic['error'], errorLog=diagnostic['errorLog'])
        except Exception as exc:
            cause = wording.why(exc, '')
            diagnostic = ErrorLogs().response(exc, "资源刷新未完成" + ('：' + cause if cause else '') + "。请检查游戏目录与读取组件。", 'internal_error', '后台素材读取：' + self.script.name)
            with self.lock:
                self.state.update(status="error", message=diagnostic['error'], errorLog=diagnostic['errorLog'])
        finally:
            if timer is not None:
                timer.cancel()
            if process is not None:
                if process.poll() is None:
                    process.kill()
                    process.wait()
                if process.stdout:
                    process.stdout.close()
            if lock_file is not None:
                lock_file.close()
            if printed is not None:
                printed.close()
            if self.on_done: self.on_done()


class StudioServer(ThreadingHTTPServer):
    daemon_threads = True
    request_queue_size = 64
    allow_reuse_address = os.name != 'nt'  # started again after a crash, on the address the open window still uses

    def __init__(self, address, store, web_root=None, locations=None):
        self._assistant = None
        super().__init__(address, StudioHandler)
        self.locations = locations
        self.error_logs = ErrorLogs()
        self.watchdog = RequestWatchdog(self.error_logs)
        self.location_lock = threading.RLock()
        from project_preferences import RequestGate
        self.project_request_gate = RequestGate()
        self.display_lock = threading.RLock()
        self.display_path = Path(os.environ.get('STUDIO_DISPLAY_SETTINGS') or settings_path().with_name('display-settings.json'))
        self.condition_presets = UserConditionPresets(self.display_path.with_name('condition-presets.json'), sys.modules[__name__])
        self.effect_presets = UserConditionPresets(self.display_path.with_name('effect-presets.json'), sys.modules[__name__], convert=False)
        self.store = store
        self.token = os.environ.pop('STUDIO_SESSION_TOKEN', '') or secrets.token_urlsafe(32)
        self.keeper = wording.keeper = self.keep_original
        self.web_root = Path(web_root or Path(__file__).parent).resolve()
        from web_assets import WebAssets
        from bench_api import DeskState
        self.web_assets = WebAssets(self.web_root)
        self.desk_state = DeskState(self.display_path.with_name('desk-state.json'), sys.modules[__name__])
        self.resources = ResourceJobs(store, self.web_root / "extract_game_assets.py")
        self.audio_resources = ResourceJobs(store, self.web_root / "extract_audio_assets.py")
        self.resources.on_done = self.audio_resources.on_done = lambda: self.media_warmup.request_scan()
        self.store.asset_catalog.request_resources = self.request_asset_resources
        self.origin = "http://127.0.0.1:" + str(self.server_port)
        self.startup = StartupPreparation(self)
        self.media_warmup = MediaWarmup(self)
        self.publisher = workshop_publish.Publisher()
        from app_updates import AppUpdates
        from error_logs import APP_VERSION
        self.updates = AppUpdates(self.web_root, APP_VERSION)
        self.update_restart_requested = False
        self.request_update_restart = self.restart_for_update

    @property
    def assistant(self):
        with self.location_lock:
            if self._assistant is None:
                import assistant
                self._assistant = assistant.Assistant(self, sys.modules[__name__])
            return self._assistant

    def keep_original(self, error=None, *, operation, detail=None):
        """What is only shown in Chinese goes into the error log as it was, without the session's token and the author's keys."""
        keys = self._assistant.secrets.all().values() if self._assistant else ()
        self.error_logs.write(error, operation=operation, detail=detail, private=(self.token, *(key for key in keys if len(key) > 5)))

    def restart_for_update(self):
        self.update_restart_requested = True
        threading.Thread(target=self.shutdown, daemon=True).start()


    def _keep_display(self, saved, before):
        """The author's settings, in the place of those that are there; `before` are the ones the change was made on. What cannot be read is put aside first,
        and where that is not possible nothing is written. A file that could only be read now, because another program held it a moment ago, keeps the rest of what stands in it."""
        from user_preferences import latest
        now = latest(self.display_path, sys.modules[__name__], '用户设置') or {}
        saved = {**now, **{key: value for key, value in saved.items() if key not in before or before[key] != value}} if now else saved
        atomic_write(self.display_path, json_bytes(saved))
        return saved

    def display_settings(self, payload=None):
        # Persist outside mods; each delta is applied to the latest saved choices.
        with self.display_lock:
            definitions = read_json(Path(__file__).with_name('workshop-features.json'), [])
            eligible = {r['id'] for r in definitions if r.get('native') is not False and not r.get('resourceOnly')}
            defaults = [r['id'] for r in sorted(definitions, key=lambda r: r.get('favoriteOrder', 100)) if r.get('defaultFavorite') and r['id'] in eligible]
            try:
                from user_preferences import load
                saved = load(self.display_path)
            except (OSError, ValueError) as error:
                raise ApiError('无法读取用户设置，原文件已保留：' + wording.why(error) + '。', 500, 'settings_unreadable')
            before = dict(saved)
            favorites = saved.get('workshopFavorites', defaults)
            if not isinstance(favorites, list): favorites = defaults
            favorites = list(dict.fromkeys(v for v in favorites if isinstance(v, str) and v in eligible))
            if payload is not None:
                if not isinstance(payload, dict) or not any(key in payload for key in ('showRecordIds', 'autoSave', 'saveOnExit', 'onboardingComplete', 'favoriteFeature', 'theme', 'idCheckExcludedProjects', 'dialogueShortcuts')):
                    raise ApiError('请选择要修改的显示、保存或收藏设置。')
                for key in ('showRecordIds', 'autoSave', 'saveOnExit', 'onboardingComplete'):
                    if key in payload and type(payload[key]) is not bool:
                        raise ApiError('保存设置必须为开启或关闭。')
                if 'dialogueShortcuts' in payload:
                    value = payload['dialogueShortcuts']
                    if not isinstance(value, dict) or set(value) != {'previous', 'next'}:
                        raise ApiError('请设置上一句和下一句的快捷键。')
                    reserved_mod = {'KeyA','KeyC','KeyV','KeyX','KeyZ','KeyY','KeyS','KeyF','KeyR','KeyP','KeyL','KeyU','KeyW','KeyQ','KeyT','KeyN','KeyH','KeyJ','KeyK','KeyI','Digit0','Equal','Minus'}
                    for shortcut in value.values():
                        if not isinstance(shortcut, str) or len(shortcut) > 64:
                            raise ApiError('快捷键格式无效。')
                        if not shortcut or shortcut in (saved.get('dialogueShortcuts') or {}).values(): continue  # one from before a rule was added does not hold the other up
                        if '+' not in shortcut or not re.fullmatch(r'(?:Mod\+)?(?:Alt\+)?(?:Shift\+)?(?:Arrow(?:Up|Down|Left|Right)|Key[A-Z]|Digit[0-9]|F(?:[1-9]|1[0-2])|Home|End|PageUp|PageDown|Equal|Minus)', shortcut):
                            raise ApiError('请使用带修饰键的组合快捷键。')
                        parts = shortcut.split('+'); key = parts[-1]
                        if ('Mod' in parts and key in reserved_mod) or key in ('F5', 'F11') or ('Alt' in parts and (key in ('ArrowLeft', 'ArrowRight', 'F4') or 'Mod' not in parts and key.startswith('Digit'))):
                            raise ApiError('此组合已用于编辑器、系统或浏览器操作，请换一个。')
                    if value['previous'] and value['previous'] == value['next']:
                        raise ApiError('上一句和下一句不能使用相同的快捷键。')
                    saved['dialogueShortcuts'] = dict(value)
                if 'idCheckExcludedProjects' in payload:
                    value = payload['idCheckExcludedProjects']
                    if not isinstance(value, list) or len(value) > 1000 or any(not isinstance(v, str) or len(v) > 512 for v in value):
                        raise ApiError('请选择要排除的模组。')
                    saved['idCheckExcludedProjects'] = list(dict.fromkeys(value))
                if 'theme' in payload:
                    if payload['theme'] not in ('night', 'day', 'auto'): raise ApiError('请选择夜、昼或跟随系统。')
                    saved['theme'] = payload['theme']
                if 'favoriteFeature' in payload:
                    change = payload['favoriteFeature']
                    if not isinstance(change, dict) or not isinstance(change.get('id'), str) or change['id'] not in eligible or type(change.get('enabled')) is not bool:
                        raise ApiError('此功能不能收藏。')
                    favorites = [v for v in favorites if v != change['id']]
                    if change['enabled']: favorites.append(change['id'])
                    saved['workshopFavorites'] = favorites
                for key in ('showRecordIds', 'autoSave', 'saveOnExit', 'onboardingComplete'):
                    if key in payload: saved[key] = payload[key]
                saved = self._keep_display(saved, before)
            shortcuts = saved.get('dialogueShortcuts', {})
            shortcuts = {key: shortcuts.get(key, default) if isinstance(shortcuts, dict) and isinstance(shortcuts.get(key, default), str) else default for key, default in [('previous', 'Alt+ArrowUp'), ('next', 'Alt+ArrowDown')]}
            return {'dialogueShortcuts': shortcuts, 'idCheckExcludedProjects': saved.get('idCheckExcludedProjects', []), 'theme': current_theme(saved.get('theme')), 'showRecordIds': saved.get('showRecordIds') is not False, 'autoSave': saved.get('autoSave') is True, 'workshopFavorites': favorites, 'saveOnExit': saved.get('saveOnExit', saved.get('autoSave',False)) is True, 'onboardingComplete': saved.get('onboardingComplete') is True}

    def server_close(self):
        if getattr(self, '_assistant', None) is not None:
            try: self._assistant.shutdown()  # the AI tools, the voice worker and a ComfyUI it has started
            except Exception: pass
        if hasattr(self, 'media_warmup'): self.media_warmup.close()
        if hasattr(self, 'publisher'):
            try: self.publisher.close()
            except Exception: pass
        try: self.store.close()
        except Exception: pass
        if wording.keeper is getattr(self, 'keeper', None): wording.keeper = None
        super().server_close()

    def cache_settings(self, payload=None):
        from storage_paths import cache_root, saved_cache_path
        from user_preferences import load
        import tempfile
        with self.display_lock:
            saved = load(self.display_path)
            before = dict(saved)
            previous = saved.get('cachePath', '')
            active = cache_root()
            if payload is not None:
                value = payload.get('path')
                if not isinstance(value, str) or not value.strip():
                    raise ApiError('缓存路径必须设置，请选择专用的缓存文件夹。')
                target = Path(value.strip()).expanduser()
                if not target.is_absolute(): raise ApiError('请填写缓存文件夹的完整路径。')
                target = target.resolve()
                from storage_paths import misplaced
                if misplaced(target):
                    raise ApiError('缓存不能放在模组文件夹内，否则游戏会将其当作模组读取。请选择其他位置。')
                if target == self.display_path.resolve().parent or target in self.display_path.resolve().parents:
                    raise ApiError('请选择单独的缓存文件夹，不要直接使用用户配置目录或磁盘根目录。')
                try:
                    target.mkdir(parents=True, exist_ok=True)
                    with tempfile.TemporaryFile(dir=target) as probe: probe.write(b'cache-path-check'); probe.flush()
                except OSError as error:
                    raise ApiError('缓存目录无法写入，请检查磁盘和权限：' + wording.why(error) + '。')
                # Only first-time setup before preparation can switch in place.
                # Later changes are saved without touching current drafts/workers.
                activate = self.startup.get()['status'] == 'idle' and self.resources.state['status'] != 'running' and self.audio_resources.state['status'] != 'running'
                old_override = os.environ.get('STUDIO_CACHE_ROOT')
                saved['cachePath'] = str(target)
                if activate:
                    old_store = self.store
                    try:
                        os.environ['STUDIO_CACHE_ROOT'] = str(target)
                        self.use_location({'mods': str(old_store.mods), 'workshop': str(old_store.workshop),
                                           'game': str(old_store.game), 'extraMods': list(map(str, old_store.extra_mods))}, migrate_cache=False)
                        self._keep_display(saved, before)
                    except Exception:
                        self.store = old_store
                        self.resources = ResourceJobs(old_store, self.web_root/'extract_game_assets.py')
                        self.audio_resources = ResourceJobs(old_store, self.web_root/'extract_audio_assets.py')
                        self.resources.on_done = self.audio_resources.on_done = lambda: self.media_warmup.request_scan()
                        if old_override is None: os.environ.pop('STUDIO_CACHE_ROOT', None)
                        else: os.environ['STUDIO_CACHE_ROOT'] = old_override
                        raise
                else:
                    # Pin the old root before committing the preference.
                    os.environ['STUDIO_CACHE_ROOT'] = str(active)
                    self._keep_display(saved, before)
                saved_cache_path.cache_clear()
                previous = str(target)
            path = str(previous or '')
            error = ''
            if path:
                try:
                    with tempfile.TemporaryFile(dir=path) as probe: probe.write(b'check'); probe.flush()
                except OSError:
                    error = '已设置的缓存目录暂时不可用，请连接对应磁盘或重新选择。'
            import storage_paths
            moved = storage_paths.moved_cache
            return {'path': path, 'activePath': str(cache_root()), 'suggestedPath': str(active), **({'movedFrom': moved[0]} if moved else {}),
                    'editorInMods': storage_paths.misplaced(storage_paths.installation_root()),
                    'required': not bool(path) or bool(error), 'error': error,
                    'restartRequired': bool(path) and Path(path) != cache_root()}

    def request_asset_resources(self, kind):
        jobs = self.audio_resources if kind == "audio" else self.resources
        state = jobs.get()
        if state["status"] == "idle":
            try: return jobs.start()
            except ApiError as error:
                if error.code != "busy": raise
                return jobs.get()
        return state

    def location_state(self):
        state = self.locations.state() if self.locations else {"managed": False, "active": {"game": str(self.store.game), "mods": str(self.store.mods)}}
        state['backups'] = self.store.backups.glance()
        state['errorLogs'] = self.error_logs.status()
        from storage_paths import storage_info
        state['storage'] = storage_info(self.store.game)
        state['needsPreparation'] = bool(state.get('active')) and (not self.store.catalog_prepared() or self.store.catalog_outdated())
        root, exists, readable = self.store.mods, False, True
        try:
            exists = root.is_dir()
            if exists and not is_workshop_path(root, self.store.workshop): next(root.iterdir(), None)
        except OSError: readable = False
        projects = self.store.projects()
        count = sum(not project.readonly for project in projects)
        message = ('已找到 ' + str(count) + ' 个本地模组。' +
                   ('文件夹尚不存在，首次新建模组时自动创建。' if not exists else
                    '文件夹无法读取，请检查访问权限。' if not readable else '') if count else
                   '文件夹无法读取，请检查访问权限或选择其他文件夹。' if not readable else
                   '文件夹尚不存在，首次新建模组时自动创建。' if not exists else
                   '未找到本地模组。可新建模组，或选择已有的模组文件夹。')
        state['modsStatus'] = {'path': str(root), 'exists': exists, 'readable': readable, 'projectCount': count,
                               'extraProjects': [str(p) for p in self.store.extra_mods], 'message': message}
        count = sum(project.readonly for project in projects)
        state['workshopStatus'] = {'path': str(self.store.workshop), 'exists': self.store.workshop.is_dir(), 'projectCount': count,
                                  'message': '已找到 ' + str(count) + ' 个订阅模组，可查看或创建副本。' if count else '未找到已下载的订阅模组。'}
        return state

    def require_location_idle(self):
        if not self.locations: raise ApiError("此窗口使用指定目录，请重新打开应用以切换目录。", 409)
        if self.resources.get()['status'] == 'running' or self.audio_resources.get()['status'] == 'running':
            raise ApiError("请等待素材读取完成后再切换目录。", 409)

    def use_location(self, row, migrate_cache=True):
        if self.publisher.busy():
            raise ApiError('请等待创意工坊发布结束后再切换游戏目录。', 409)
        self.publisher.close()
        self.publisher = workshop_publish.Publisher()
        if hasattr(self, "media_warmup"): self.media_warmup.close()
        try: self.store.close()
        except Exception: pass
        backup_override = self.store.backups.fixed_root
        self.store = StudioStore(row['mods'],row['workshop'],row['game'],row.get('extraMods', []), self.store.asset_catalog.settings_path, self.store.backups.root, migrate_cache=migrate_cache)
        self.store.backups.fixed_root = backup_override
        self.resources = ResourceJobs(self.store,self.web_root / 'extract_game_assets.py')
        self.audio_resources = ResourceJobs(self.store,self.web_root / 'extract_audio_assets.py')
        self.resources.on_done = self.audio_resources.on_done = lambda: self.media_warmup.request_scan()
        self.store.asset_catalog.request_resources = self.request_asset_resources
        self.media_warmup = MediaWarmup(self)
        self.startup = StartupPreparation(self)

    def select_game(self, path):
        self.require_location_idle()
        try: row = self.locations.choose(path)
        except (ValueError, TypeError) as error: raise ApiError(wording.told(error, "请选择包含 StudentAge.exe 和 StudentAge_Data 的游戏文件夹。"))
        self.use_location(row)
        return self.location_state()

    def select_mods(self, path):
        self.require_location_idle()
        try: row, selected = self.locations.choose_mods(path)
        except (ValueError, TypeError, RuntimeError) as error:
            wording.keep(error, '选择模组文件夹')
            raise ApiError(wording.told(error))
        self.use_location(row)
        state = self.location_state()
        if selected:
            project = next((p for p in self.store.projects() if str(p.path) == selected), None)
            if project: state['selectedProjectId'] = project.id
        return state

    def prepare_game(self, tell=False):
        if not self.location_state().get('active'): raise ApiError("请先选择游戏目录。",409)
        before = self.store.catalog_prepared()
        if not before or self.store.catalog_outdated():
            tried = self.store._cfg_bundles() if before else None
            self.store.original_dialogue.close()  # Windows replaces no file that is open
            try:
                try:
                    result = subprocess.run(worker_command(self.web_root / 'extract_catalog.py',self.store.game), capture_output=True, text=True, encoding='utf-8', timeout=180, **process_options())
                except subprocess.TimeoutExpired: raise ApiError("游戏配置读取超时，请重试。",503)
                if result.returncode:
                    cause = wording.output(result.stderr, '')
                    raise ApiError("游戏配置读取失败" + ('：' + cause if cause else '') + '。' + ('' if '请' in cause else "请检查游戏文件完整性和目录写入权限。"),503) from RuntimeError((result.stderr or '')[-4000:])
            except ApiError as error:
                if not before: raise
                # The game has been updated and its new tables cannot be read. Those of the version before are still there to work with.
                self.store._catalog_tried = tried
                self.error_logs.write(error, operation='读取更新后的游戏配置')
                if tell: raise ApiError('游戏已更新，但新的配置未能读取，继续使用原有的配置。' + error.message, 503)
        return self.location_state()


# Shown when an address is opened by itself and cannot be: the editor's own requests are answered as JSON.
FAILED_PAGE = '''<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="color-scheme" content="light dark"><title>页面无法显示</title>
<style>body{margin:0;min-height:100vh;display:grid;place-items:center;font:15px/1.8 system-ui,"PingFang SC","Microsoft YaHei",sans-serif}main{max-width:620px;padding:26px 32px}h1{margin:0 0 10px;font-size:19px}p{margin:0;overflow-wrap:anywhere}</style>
<main><h1>页面无法显示</h1><p>%(message)s</p></main></html>'''


class StudioHandler(BaseHTTPRequestHandler):
    server_version = "StudentAgeStudio"
    # Keep-alive: a story page issues hundreds of small requests, and on Windows every new loopback
    # connection plus its handler thread costs noticeably more than reusing one. Nagle is disabled because
    # headers and body are written separately; idle connections end after the timeout.
    protocol_version = "HTTP/1.1"
    disable_nagle_algorithm = True
    timeout = 60
    error_message_format = FAILED_PAGE

    def leave_gate(self):
        """Replaced for every request that goes through the gate of the mod settings; the assistant's own do not."""

    def log_message(self, *_):
        pass  # Never log URLs containing local session tokens or request bodies.

    def send_response(self, code, message=None):
        super().send_response(code, '')  # the words in a status line can only be English, and a browser may show them: the number is enough

    def send_error(self, code, message=None, explain=None):
        """What the library refuses by itself: damaged requests and methods nobody has written."""
        super().send_error(code, {414: '请求地址过长。', 431: '请求头过长。', 501: '请求方法不支持。', 505: '请求的协议版本不支持。'}.get(code, '请求格式无效。'))

    def verify_request(self, needs_token=True):
        if self.headers.get("Host") != "127.0.0.1:" + str(self.server.server_port):
            raise ApiError("本地访问地址无效。", 403)
        origin = self.headers.get("Origin")
        if origin and origin != self.server.origin:
            raise ApiError("不允许其他网站访问本地编辑器。", 403)
        if self.headers.get("Sec-Fetch-Site") == "cross-site":
            raise ApiError("不允许跨站请求。", 403)
        if needs_token:
            query = urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query)
            token = self.headers.get("X-Studio-Token") or query.get("token", [""])[0]
            if not isinstance(token, str) or not hmac.compare_digest(token, self.server.token):
                raise ApiError("本地会话已失效，请重新打开应用。", 403, "unauthorized")

    def send_data(self, data, content_type, status=200, extra=None, cache="no-store"):
        self.settle_body()
        if status >= 500:
            self.close_connection = True  # the handler failed midway; do not reuse this connection
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", cache)
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Cross-Origin-Resource-Policy", "same-origin")
        for key, value in (extra or {}).items():
            self.send_header(key, value)
        if self.close_connection:
            self.send_header("Connection", "close")
        self.end_headers()
        self.wfile.write(data)

    def send_json(self, value, status=200):
        advanced = getattr(self.server.store.talk_segments.request_context, 'advanced', None)
        extra = {'X-Studio-Talk-Generation': advanced[0], 'X-Studio-Talk-Revision': advanced[1],
                 'X-Studio-Talk-Epoch': str(advanced[2])} if advanced and status < 400 else {}
        # What this request wrote, so that the window can tell its own writes from somebody else's.
        trail = getattr(self.server.store.talk_segments.request_context, 'trail', None)
        if trail:
            unbroken = all(a[0] == b[0] and a[2] == b[1] for a, b in zip(trail, trail[1:]))
            extra['X-Studio-Write'] = (trail[0][1] if unbroken else '-') + ':' + trail[-1][2]
            extra['X-Studio-Tables'] = ','.join(sorted({t for step in trail for t in step[3]})[:80])
        if status >= 400 and isinstance(value, dict) and isinstance(value.get('error'), str):  # whatever a library had to say about it
            said = wording.words(value['error'])
            if said != value['error']: wording.keep(value['error'], self.command + ' ' + urllib.parse.urlsplit(self.path).path)
            if self.command == 'GET' and 'text/html' in (self.headers.get('Accept') or ''):  # opened as a page of its own, not asked for by the editor
                return self.send_data((FAILED_PAGE % {'message': html.escape(said)}).encode('utf-8'), 'text/html; charset=utf-8', status)
            value = {**value, 'error': said}
        self.send_data(json_bytes(value), "application/json; charset=utf-8", status, extra=extra)

    def native_condition_warnings(self, project_id):
        # Prepare the disk snapshot before capturing a segmented generation.
        # Never run this scan in a save request or after loading an active draft.
        from native_condition_migration import repair
        try:
            return repair(self.server.store, project_id, sys.modules[__name__]).get('warnings', [])
        except ApiError as error:
            return ['旧版条件自动修复未完成，原文件已保留，请手动检查：' + error.message]
        except Exception as error:
            diagnostic = self.error_response(error, '旧版条件修复未完成，仍可继续编辑。',
                                             'native_condition_repair_failed', 'GET')
            return ['旧版条件自动修复未完成，原文件已保留；仍可继续编辑。' +
                    (' 错误日志：' + diagnostic['errorLog'] if diagnostic.get('errorLog') else '')]

    def send_file(self, path):
        self.settle_body()
        stat = path.stat()
        length = stat.st_size
        etag = '"' + hashlib.sha256((str(path) + str((stat.st_mtime_ns, stat.st_ctime_ns, stat.st_size))).encode()).hexdigest()[:32] + '"'
        if not self.headers.get('Range') and self.headers.get('If-None-Match') == etag:
            self.send_response(304)
            self.send_header('ETag', etag)
            self.send_header('Cache-Control', 'private, no-cache')
            self.send_header('Cross-Origin-Resource-Policy', 'same-origin')
            if self.close_connection:
                self.send_header('Connection', 'close')
            self.end_headers()
            return
        start, end, partial = 0, length - 1, False
        requested = self.headers.get("Range")
        if requested:
            match = re.fullmatch(r"bytes=([0-9]*)-([0-9]*)", requested.strip())
            if not match or not any(match.groups()):
                raise ApiError("资源范围无效。", 416)
            if match.group(1):
                start = int(match.group(1))
                end = min(int(match.group(2)), end) if match.group(2) else end
            else:
                start = max(0, length - int(match.group(2)))
            if start >= length or start > end:
                raise ApiError("资源范围超出文件。", 416)
            partial = True
        # Open before committing media headers: an unreadable cache file must
        # produce a normal JSON error, never a partial audio response.
        with path.open("rb") as stream:
            self.send_response(206 if partial else 200)
            self.send_header("Content-Type", mimetypes.guess_type(path.name)[0] or "application/octet-stream")
            self.send_header("Content-Length", str(end - start + 1))
            self.send_header("Accept-Ranges", "bytes")
            self.send_header("Cache-Control", "private, no-cache")
            self.send_header("ETag", etag)
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Cross-Origin-Resource-Policy", "same-origin")
            if partial:
                self.send_header("Content-Range", "bytes " + str(start) + "-" + str(end) + "/" + str(length))
            if self.close_connection:
                self.send_header("Connection", "close")
            self.end_headers()
            self.leave_gate()  # a player reads on only as it plays: the mod settings must not wait for the end of the music
            stream.seek(start)
            remaining = end - start + 1
            while remaining:
                try: data = stream.read(min(65536, remaining))
                except OSError: data = b''  # the headers are out, an answer in words would only be taken for a part of the file
                if not data:
                    self.close_connection = True  # File shrank: the promised length was not sent.
                    break
                self.wfile.write(data)
                remaining -= len(data)

    def dispatch(self, method):
        parsed = urllib.parse.urlsplit(self.path)
        route = parsed.path
        query = urllib.parse.parse_qs(parsed.query)
        self.verify_request(needs_token=route.startswith("/api/"))
        if route.startswith('/api/updates'):
            try:
                if method == 'GET' and route == '/api/updates':return self.send_json(self.server.updates.status())
                if method == 'POST':
                    if route == '/api/updates/healthy':
                        from update_bootstrap import mark_healthy
                        mark_healthy();return self.send_json({'ok':True})
                    if route == '/api/updates/check':return self.send_json(self.server.updates.check())
                    if route == '/api/updates/download':return self.send_json(self.server.updates.download())
                    if route == '/api/updates/old':return self.send_json(self.server.updates.back_to_old())
                    if route in ('/api/updates/restart','/api/updates/rollback'):
                        result=self.server.updates.activate(rollback=route.endswith('/rollback'))
                        self.send_json(result)
                        threading.Timer(.5,self.server.request_update_restart).start()
                        return
                raise ApiError('未知的更新操作。',404)
            except ValueError as error:
                wording.keep(error,'在线更新')
                raise ApiError(wording.told(error),400)
        if method == "GET":
            if route in {'/api/videos', '/api/video-folder', '/api/video-file'}:
                import screen_videos
                values = {key: entries[0] for key, entries in query.items()}
                if route == '/api/video-folder':
                    return self.send_json(screen_videos.folder_get(self.server.store, sys.modules[__name__]))
                if route == '/api/video-file':
                    return self.send_file(screen_videos.file_path(self.server.store, sys.modules[__name__], values))
                return self.send_json(screen_videos.access(self.server.store, sys.modules[__name__], values))
            if route.startswith('/pack/'):
                name, _, kind = route[6:].rpartition('.')
                built = self.server.web_assets.bundle(name, kind) if kind in ('js', 'css') else None
                if not built: raise ApiError('页面不存在。', 404)
                # The address carries a build stamp, so the web view may keep the bundle for good.
                return self.send_data(built[0], 'text/javascript; charset=utf-8' if kind == 'js' else 'text/css; charset=utf-8', cache='private, max-age=31536000, immutable')
            if route.startswith('/scene/'):
                picture = self.server.web_assets.scene(route)
                if not picture: raise ApiError('页面不存在。', 404)
                return self.send_data(picture, 'image/webp', cache='private, max-age=31536000, immutable')
            if route.startswith('/sound/'):
                sound = self.server.web_assets.sound(route)
                if not sound: raise ApiError('页面不存在。', 404)
                return self.send_data(sound, 'audio/mpeg', cache='private, max-age=31536000, immutable')
            if route == "/api/bench":
                import bench_api
                return self.send_json(bench_api.read(self.server.store, *(query.get(k, [''])[0] for k in ('projectId', 'tables', 'refs', 'known')), sys.modules[__name__]))
            if route == "/api/bench-index":
                import bench_api
                return self.send_json(bench_api.index(self.server.store, query.get('projectId', [''])[0], sys.modules[__name__]))
            if route == "/api/bench-check":
                import mod_check
                return self.send_json(mod_check.run(self.server.store, query.get('projectId', [''])[0], sys.modules[__name__]))
            if route == "/api/bench-images":
                import bench_api
                return self.send_json(bench_api.images(self.server.store, *(query.get(k, [''])[0] for k in ('projectId', 'prefix')), sys.modules[__name__]))
            if route == "/api/bench-talks":
                import bench_api
                return self.send_json(bench_api.talks(self.server.store, query.get('projectId', [''])[0], {k: v[0] for k, v in query.items()}, sys.modules[__name__]))
            if route == "/api/bench-owner":
                import bench_api
                return self.send_json(bench_api.owner(self.server.store, *(query.get(k, [''])[0] for k in ('projectId', 'table', 'id')), sys.modules[__name__]))
            if route == "/api/draft":
                import save_all
                return self.send_json(save_all.draft(self.server.store, query.get("projectId", [""])[0], sys.modules[__name__], query.get("window", [""])[0]))
            if route in ("/api/bench-art-folders", "/api/bench-files"):
                import bench_api
                return self.send_json(bench_api.art_folders(self.server.store) if route.endswith("folders") else bench_api.files(self.server.store, query.get("projectId", [""])[0], sys.modules[__name__]))
            if route in ("/api/bench-event-links", "/api/bench-event-search"):
                import bench_api
                project = query.get("projectId", [""])[0]
                return self.send_json(bench_api.event_page(self.server.store, project, sys.modules[__name__]) if route.endswith("links") else bench_api.event_search(self.server.store, project, query.get("q", [""])[0], sys.modules[__name__]))
            if route == "/api/bench-switches":
                import bench_api
                return self.send_json(bench_api.switches(self.server.store, query.get('projectId', [''])[0], sys.modules[__name__]))
            if route in ("/api/bench-dialogues", "/api/bench-timeline"):
                import bench_api
                return self.send_json((bench_api.timeline if route.endswith("timeline") else bench_api.dialogues)(self.server.store, query.get('projectId', [''])[0], sys.modules[__name__]))
            if route == "/api/bench-usages":
                import bench_api
                return self.send_json(bench_api.usages(self.server.store, *(query.get(k, [''])[0] for k in ('projectId', 'table', 'id')), sys.modules[__name__]))
            if route == "/api/bench-art":
                import bench_api
                return self.send_json(bench_api.art(self.server.store, query.get('prefix', [''])[0], query.get('q', [''])[0]))
            if route == "/api/desk-state":
                return self.send_json(self.server.desk_state.load())
            if route == "/api/startup-preparation":
                return self.send_json(self.server.startup.get())
            if route == "/api/ids":
                return self.send_json(self.server.store.record_ids.public(query.get('projectId',[''])[0], wire=True))
            if route == "/api/ids/moves":
                return self.send_json({'moves': self.server.store.record_ids.moved(query.get('projectId', [''])[0], int(query.get('after', ['0'])[0] or 0))})
            if route == "/api/space-head":
                return self.send_file(self.server.store.space.head(query.get('projectId',[''])[0],query.get('personId',[''])[0]))
            if route == "/api/minigame-image":
                from minigame_assets import image_file
                return self.send_file(image_file(self.server.store.game,query.get("path",[""])[0]))
            if route == "/api/preview-ui":
                from preview_ui import resources, resource_file
                name = query.get("resource", [""])[0]
                return self.send_file(resource_file(self.server.store.game, name)) if name else self.send_json(resources(self.server.store.game))
            if route == "/api/social-emojis":
                from social_media import emoji_atlas
                return self.send_file(emoji_atlas(self.server.store.game))
            if route == "/api/social-image":
                return self.send_file(self.server.store.asset(query.get("projectId", [""])[0], query.get("path", [""])[0]))
            if route == "/api/asset-folders":
                return self.send_json(self.server.store.asset_catalog.folders())
            if route == "/api/asset-catalog":
                self.server.media_warmup.request_scan()
                return self.send_json(self.server.store.asset_catalog.list({key: value[0] for key, value in query.items()}))
            if route == "/api/asset-preview":
                return self.send_file(self.server.store.asset_catalog.preview({key: value[0] for key, value in query.items()}))
            if route == "/api/cache-settings":
                return self.send_json(self.server.cache_settings())
            if route == "/api/game-locations":
                return self.send_json(self.server.location_state())
            if route == "/api/publish-preview":
                project = self.server.store.project(query.get('projectId', [''])[0], writable=True)
                path = workshop_publish.resolve_preview(sys.modules[__name__], project, {}, {'previewPath': query.get('path', ['preview.jpg'])[0]})
                return self.send_file(path)
            if route == "/api/publish-status":
                result = self.server.publisher.status(query.get('jobId', [''])[0])
                if result is None:
                    raise ApiError('未找到该发布任务。', 404, 'not_found')
                return self.send_json(result)
            if route == "/api/publish-prereq":
                return self.send_json(self.server.publisher.prereq(
                    self.server.store, sys.modules[__name__], query.get('projectId', [''])[0]))
            if route == "/api/project-preferences":
                if query.get("startup", [""])[0] == "1":
                    return self.send_json({"defaultProjectId": self.server.store.project_preferences.saved.get("defaultProjectId", "")})
                return self.send_json(self.server.store.project_preferences.public())
            if route == "/api/projects":
                return self.send_json([project.public() for project in self.server.store.project_list()])
            if route == "/api/condition-presets":
                return self.send_json((self.server.effect_presets if query.get('kind', [''])[0] == 'effect' else self.server.condition_presets).access())
            if route == '/api/project-revision':
                return self.send_json(self.server.store.talk_segments.refresh_revision(query.get('id', [''])[0], query.get('generation', [''])[0], query.get('revision', [''])[0]))
            if route == "/api/project":
                condition_warnings = self.native_condition_warnings(query.get('id', [''])[0])
                from playback_repair import repair
                repair_warning=None
                try:repair(self.server.store,query.get("id", [""])[0])
                except ApiError as error:repair_warning='自动播放修复暂未完成，原文件已保留：'+error.message
                except Exception as error:
                    diagnostic=self.error_response(error,'自动播放修复未完成，仍可继续编辑。','playback_repair_failed',method)
                    repair_warning='自动播放修复未完成，已跳过；仍可继续编辑。'+(' 错误日志：'+diagnostic['errorLog'] if diagnostic.get('errorLog') else '')
                expanded=[v for v in query.get('originalEvents', [''])[0].split(',') if v.strip().isdigit()]
                if query.get('talkStorage', [''])[0] == 'segmented':
                    from talk_segments import SegmentError
                    try:
                        data=self.server.store.talk_segments.open(query.get('id', [''])[0], expanded)
                    except (SegmentError, OSError, UnicodeError, json.JSONDecodeError) as error:
                        # Everything is read at once instead. Nothing is missing and the author has nothing to do about it: it only goes to the log.
                        data=self.server.store.load(query.get('id', [''])[0], expanded)
                        self.error_response(error,'对话分段读取未成功，已改为完整读取。','segment_cache_failed',method)
                else:
                    data=self.server.store.load(query.get("id", [""])[0], expanded)
                if query.get('talkStorage', [''])[0] in ('indexed', 'segmented') and 'segmentedTalks' not in data and not data.get('unreadableTables', {}).get('talks'):
                    # Keep a read-only JSON base in the browser. Rows are decoded on access,
                    # and history stores only changed rows instead of cloning the full table.
                    data['indexedTalks'] = {'version': 1, 'rows': [[key, json.dumps(row, ensure_ascii=False, separators=(',', ':'))] for key, row in data.pop('talks', {}).items()]}
                if repair_warning:data.setdefault('warnings',[]).append(repair_warning)
                data.setdefault('warnings', []).extend(condition_warnings)
                return self.send_json({**data, 'nativeRounds': self.server.store.native_rounds()})
            if route == "/api/workshop":
                project_id = query.get('projectId', [''])[0]
                condition_warnings = self.native_condition_warnings(project_id)
                return self.send_json({**self.server.store.workshop_info(project_id), 'warnings': condition_warnings})
            if route == "/api/workshop-tables":
                return self.send_json(self.server.store.workshop_tables(query.get('projectId', [''])[0]))
            if route == "/api/table":
                return self.send_json(self.server.store.table(query.get("projectId", [""])[0], query.get("name", [""])[0]))
            if route == "/api/manifest":
                return self.send_json(self.server.store.manifest(query.get("projectId", [""])[0]))
            if route == "/api/editor-music":
                import editor_music
                return self.send_json(editor_music.access(self.server.store,sys.modules[__name__]))
            if route == "/api/editor-music-file":
                import editor_music
                return self.send_file(editor_music.media(sys.modules[__name__],query.get("id",["tooi-sora"])[0]))
            if route == "/api/plugins":
                import plugin_mode
                return self.send_json(plugin_mode.load(self.server.store,query.get("projectId",[""])[0],sys.modules[__name__]))
            if route == "/api/audio":
                return self.send_json(self.server.store.audio_files(query.get("projectId", [""])[0]))
            if route == "/api/resource-status":
                return self.send_json(self.server.resources.get())
            if route == "/api/assets":
                path = self.server.store.asset(query.get("projectId", [""])[0], query.get("path", [""])[0], thumbnail={"1": True, "face": "face"}.get(query.get("thumbnail", [""])[0], False))
                return self.send_file(path)
            if route == "/api/exports":
                path = self.server.store.export_file(query.get("name", [""])[0])
                return self.send_data(path.read_bytes(), "application/json" if path.suffix == ".json" else "text/plain; charset=utf-8",
                                      extra={"Content-Disposition": "attachment; filename*=UTF-8''" + urllib.parse.quote(path.name)})
            if route == "/api/ai-tools":
                from ai_guide import launch_commands
                return self.send_json(launch_commands(self.server.web_root))
            if route == "/api/json-files":
                return self.send_json(self.server.store.json_files(query.get("projectId", [""])[0]))
            if route == "/api/talk-ui":
                # Original talk bubble artwork (extracted by tools/extract_talk_bubble.py); 404 until extracted.
                from ui_resources import resource_manifest, resource_path
                name = query.get("resource", [""])[0]
                try:
                    return self.send_file(resource_path('talk', name, self.server.store.game)) if name else self.send_json(resource_manifest('talk', self.server.store.game))
                except (FileNotFoundError, OSError, ValueError):
                    raise ApiError("原版气泡素材尚未提取。", 404)
            if route == "/api/cg-ui":
                from ui_resources import resource_manifest, resource_path
                name = query.get("resource", [""])[0]
                return self.send_file(resource_path('cg', name, self.server.store.game)) if name else self.send_json(resource_manifest('cg', self.server.store.game))
            if route == '/api/external-dialogues':
                import external_dialogues
                return self.send_json(external_dialogues.load(self.server.store,query.get('projectId',[''])[0],sys.modules[__name__],metadata=query.get('metadata',[''])[0]=='1'))
            if route == "/api/display-settings":
                return self.send_json(self.server.display_settings())
            if route in ("/", "/index.html"):
                path = self.server.web_root / "index.html"
                if not path.is_file():
                    raise ApiError("应用界面文件缺失。", 503)
                page = path.read_text(encoding="utf-8")
                if os.name == "nt": page = page.replace("⇧", "Shift+").replace("⌘", "Ctrl+")
                page = page.replace('<script>window.STUDIO_TOKEN = "__STUDIO_TOKEN__";</script>', "")
                nonce = secrets.token_urlsafe(18)
                preferences = self.server.display_settings()
                bootstrap = '<script nonce="' + nonce + '">window.STUDIO_TOKEN=' + json.dumps(self.server.token) + ';window.STUDIO_BOOTSTRAPPING=true;window.STUDIO_DISPLAY_IDS=' + json.dumps(preferences['showRecordIds']) + ';window.STUDIO_AUTO_SAVE=' + json.dumps(preferences['autoSave']) + ';window.STUDIO_SAVE_ON_EXIT='+json.dumps(preferences['saveOnExit'])+';window.STUDIO_ONBOARDING_COMPLETE='+json.dumps(preferences['onboardingComplete'])+';window.STUDIO_WORKSHOP_FAVORITES=' + json.dumps(preferences['workshopFavorites']) + ';window.STUDIO_DIALOGUE_SHORTCUTS=' + json.dumps(preferences['dialogueShortcuts']).replace('<', '\\u003c') + ";</script>"
                from error_logs import APP_VERSION, display_version
                bootstrap = bootstrap.replace('</script>', ';window.STUDIO_VERSION='+json.dumps(display_version(APP_VERSION))+';</script>')
                try:
                    auto_backup = self.server.store.backups.settings()['autoBackup']
                except Exception:
                    auto_backup = False
                bootstrap = bootstrap.replace('</script>', ';window.STUDIO_AUTO_BACKUP='+json.dumps(auto_backup)+';</script>')
                assets = self.server.web_assets
                inline = lambda value: json.dumps(value, ensure_ascii=False).replace('<', '\\u003c')
                bootstrap = bootstrap.replace('</script>', ';window.STUDIO_THEME=' + json.dumps(preferences['theme']) + ';document.documentElement.dataset.theme=STUDIO_THEME==="auto"?(matchMedia("(prefers-color-scheme: light)").matches?"day":"night"):STUDIO_THEME;'
                                              'window.STUDIO_PACKS=' + inline(assets.public()) + ';window.STUDIO_BUILD=' + json.dumps(assets.build()) + ';window.STUDIO_DESK_STATE=' + inline(self.server.desk_state.load()) + ';</script>')
                page = page.replace('__BUILD__', assets.build())
                page = page.replace("</head>", bootstrap + "</head>", 1) if "</head>" in page else bootstrap + page
                policy = "default-src 'none'; script-src 'self' 'wasm-unsafe-eval' 'nonce-" + nonce + "'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; media-src 'self' blob:; connect-src 'self'; font-src 'self' data:; base-uri 'none'; frame-ancestors 'none'; form-action 'self'"
                return self.send_data(page.encode(), "text/html; charset=utf-8", extra={"Content-Security-Policy": policy})
            file = self.server.web_assets.file(route)
            if file:
                data = file.read_bytes()
                if os.name == "nt" and file.suffix == ".js": data = self.server.web_assets.localize(data.decode("utf-8")).encode("utf-8")
                return self.send_data(data, mimetypes.guess_type(file.name)[0] or "application/octet-stream")
            raise ApiError("页面不存在。", 404)
        if method == "POST":
            if route == '/api/video-import':
                import video_transcode
                if self.headers.get('Content-Type', '').split(';', 1)[0].strip() != 'application/octet-stream':
                    raise ApiError('请上传完整的视频文件。', 415)
                if self.headers.get('Transfer-Encoding'):
                    raise ApiError('请求格式不支持。', 400)
                try:
                    length = int(self.headers.get('Content-Length', '0'))
                except ValueError:
                    raise ApiError('请求长度无效。')
                if length <= 0 or length > video_transcode.MAX_INPUT:
                    raise ApiError('上传视频为空或超过 256 MB。', 413)
                extension = Path(query.get('fileName', [''])[0]).suffix.lower()
                if extension not in video_transcode.EXTENSIONS:
                    raise ApiError('请选择 MP4、WebM、MOV、MKV、AVI、M4V、MPEG 或 MPG 视频。')
                payload = {key: query.get(key, [''])[0] for key in ('projectId', 'revision', 'fileName')}
                payload['revision'] = self.server.store.revision(self.server.store.project(payload['projectId'], writable=True))
                with tempfile.TemporaryDirectory(prefix='student-age-video-upload-') as temporary:
                    source = Path(temporary) / ('source' + extension)
                    with source.open('xb') as stream:
                        remaining = length
                        while remaining:
                            chunk = self.rfile.read(min(1024 * 1024, remaining))
                            if not chunk:
                                self.close_connection = True
                                raise ApiError('视频上传未完成，请重新导入。')
                            stream.write(chunk)
                            remaining -= len(chunk)
                    self._body_consumed = True
                    return self.send_json(self.server.store.import_video(payload, source), 201)
            if self.headers.get("Content-Type", "").split(";", 1)[0].strip() != "application/json":
                raise ApiError("请求格式必须是 JSON。", 415)
            if self.headers.get("Transfer-Encoding"):
                raise ApiError("请求格式不支持。", 400)
            try:
                length = int(self.headers.get("Content-Length", "0"))
            except ValueError:
                raise ApiError("请求长度无效。")
            if length <= 0 or length > MAX_JSON:
                raise ApiError("请求为空或超过大小限制。", 413)
            try:
                body = self.rfile.read(length)
                self._body_consumed = True
                payload = json.loads(body, parse_constant=lambda value: (_ for _ in ()).throw(ValueError(value)))
            except (ValueError, UnicodeError, RecursionError):
                raise ApiError("请求 JSON 无效。")
            if not isinstance(payload, dict):
                raise ApiError("请求内容必须为对象。")
            # These only add something. Whatever changed on disk meanwhile is no reason to refuse them.
            if route in ADDITIVE and isinstance(payload.get('projectId'), str) and 'revision' in payload:
                payload['revision'] = self.server.store.revision(self.server.store.project(payload['projectId'], writable=True))
            if route in {'/api/video-folder', '/api/video-settings', '/api/video-library-import'}:
                import screen_videos
                if route == '/api/video-folder':
                    return self.send_json(screen_videos.folder_set(self.server.store, sys.modules[__name__], payload))
                if route == '/api/video-settings':
                    return self.send_json(screen_videos.settings_save(self.server.store, sys.modules[__name__], payload))
                source, row = screen_videos.resolve_import(self.server.store, sys.modules[__name__], payload)
                if payload.get('source') == 'mod' and payload.get('sourceProjectId') == payload.get('projectId'):
                    return self.send_json({'ok': True, 'reference': True, 'imported': False,
                        'projectId': payload['projectId'], 'id': row['id'], 'row': row,
                        'revision': payload['revision']})
                return self.send_json(self.server.store.import_video({**payload, 'row': row}, source), 201)
            if route == "/api/project-preferences":
                from project_preferences import update
                return self.send_json(update(self.server, payload))
            if route == "/api/condition-presets":
                return self.send_json((self.server.effect_presets if payload.get('kind') == 'effect' else self.server.condition_presets).access(payload))
            if route == "/api/cache-settings":
                return self.send_json(self.server.cache_settings(payload))
            if route == "/api/display-settings":
                return self.send_json(self.server.display_settings(payload))
            if route == "/api/asset-folders":
                result = self.server.store.asset_catalog.set_folder(payload)
                self.server.media_warmup.request_scan()
                return self.send_json(result)
            if route == '/api/open-sponsor':
                import webbrowser
                if not webbrowser.open('https://afdian.com/a/stundet-age-studio', new=2):
                    raise ApiError('无法打开系统浏览器，请访问 https://afdian.com/a/stundet-age-studio 。')
                return self.send_json({'ok': True})
            if route == '/api/open-storage':
                from storage_paths import user_data_root, cache_root
                from platform_support import open_directory
                if payload.get('kind') not in ('userData','cache'): raise ApiError('未知的存储目录。')
                folder = user_data_root() if payload['kind'] == 'userData' else cache_root()
                folder.mkdir(parents=True,exist_ok=True)
                open_directory(folder)
                return self.send_json({'ok':True})
            if route == '/api/asset-catalog-reveal':
                return self.send_json(self.server.store.asset_catalog.reveal({key: str(value) for key, value in payload.items()}))
            if route == '/api/asset-catalog-delete':
                return self.send_json(self.server.store.asset_catalog.delete_asset(payload))
            if route == "/api/asset-library-import":
                return self.send_json(self.server.store.asset_catalog.import_folder(payload), 201)
            if route == "/api/asset-catalog-import":
                if isinstance(payload.get("assetIds"), list):
                    return self.send_json(self.server.store.asset_catalog.import_assets(payload), 201)
                return self.send_json(self.server.store.asset_catalog.import_asset(payload), 201)
            if route == "/api/game-scan":
                if not self.server.locations: raise ApiError("此窗口使用指定目录。",409)
                return self.send_json(self.server.locations.start(deep=payload.get('deep') is True))
            if route == "/api/game-scan-cancel":
                if self.server.locations: self.server.locations.cancel.set()
                return self.send_json(self.server.location_state())
            if route == "/api/game-select":
                return self.send_json(self.server.select_game(payload.get('game')))
            if route == "/api/mods-select":
                return self.send_json(self.server.select_mods(payload.get('mods')))
            if route == "/api/game-prepare":
                return self.send_json(self.server.prepare_game())
            if route == "/api/startup-preparation":
                return self.send_json(self.server.startup.start(payload.get("projectId"), payload.get("foldersOnly") is True))
            if route == "/api/error-log-settings":
                return self.send_json(self.server.error_logs.configure(payload))
            if route == "/api/backup-settings":
                return self.send_json(self.server.store.backups.configure(payload))
            if route == "/api/error-logs/window":  # what went wrong in the window, where only its Chinese summary was shown
                self.server.error_logs.write(detail=str(payload.get('text') or '')[:4000], operation='界面 ' + str(payload.get('where') or '')[:200], private=(self.server.token,))
                return self.send_json({'ok': True})
            if route == "/api/open-error-logs":
                from platform_support import open_directory
                self.server.error_logs.root.mkdir(parents=True, exist_ok=True)
                open_directory(self.server.error_logs.root)
                return self.send_json(self.server.error_logs.status())
            if route == "/api/open-backups":
                state = self.server.store.backups.status()
                reveal_file(Path(state['path']))
                return self.send_json(state)
            if self.server.locations and not self.server.locations.active and self.server.unplaced:
                raise ApiError("请先选择《学生时代》的安装目录。",409)
            if route == "/api/portrait-dimensions":
                paths = payload.get("paths", [])
                if not isinstance(paths, list) or len(paths) > 128:
                    raise ApiError("立绘尺寸请求无效。")
                from extract_game_assets import native_portrait_paths, portrait_dimensions
                with self.server.location_lock:
                    store = self.server.store
                    with store.lock:
                        store.project(payload.get("projectId"))
                        game, catalog = store.game, store.catalog()
                result = portrait_dimensions(game, catalog, paths)
                # An exported preview is scaled to a shared height, so its pixels are not
                # the runtime size the game lays out with. Native portraits stay
                # unanswered until the game texture is measured, and the editor keeps
                # asking; only non-native images fall back to their own pixels.
                native = native_portrait_paths(catalog, paths)
                for path in paths:
                    if path in result or path in native:continue
                    try:
                        with Image.open(store.asset(payload.get('projectId'),path)) as source:result[path]=list(source.size)
                    except (ApiError,OSError,ValueError):pass
                return self.send_json(result)
            if route == "/api/portraits":
                self.server.store.project(payload.get("projectId"))
                if str(payload.get("role")) not in self.server.store.catalog().get("persons", {}):
                    raise ApiError("未找到原版人物模型。自建人物使用导入的表情图片。", 404)
                try: result=expression_status(self.server.store.game, payload.get("role"),payload.get("grade"),payload.get("cloth"),payload.get("face",0),request=True,gender=payload.get("gender",1))
                except ValueError as error:
                    wording.keep(error, '人物表情')
                    raise ApiError(wording.told(error))
                return self.send_json(result)
            if route in ('/api/talk-segments/page', '/api/talk-segments/search'):
                from talk_segments import SegmentError
                try:
                    with self.server.store.lock:
                        generation = self.server.store.talk_segments.get(payload.get('projectId'), payload.get('generation'))
                        result = (generation.page(payload.get('ids')) if route.endswith('/page') else
                                  generation.search(payload.get('query'), payload.get('offset', 0), content_only=payload.get('contentOnly', False), body_only=payload.get('bodyOnly', False)))
                        return self.send_json(result)
                except SegmentError as error:
                    raise ApiError(wording.told(error), 422, 'segment_unavailable') from error
            if route == "/api/restore-original-event":
                return self.send_json(save_review.perform(self.server.store.restore_original_event, payload, ApiError))
            if route == "/api/story/native":
                return self.send_json(self.server.store.native_story_rows(payload))
            if route == "/api/story/renumber":
                return self.send_json(self.server.store.renumber_rows(payload))
            if route == "/api/backup":
                return self.send_json(self.server.store.backups.create(payload), 201)
            if route == "/api/publish-prereq":
                return self.send_json(self.server.publisher.prereq(self.server.store, sys.modules[__name__], payload.get('projectId'), payload))
            if route == "/api/publish-preview":
                return self.send_json(self.server.publisher.cover(self.server.store, sys.modules[__name__], payload))
            if route == "/api/publish-recover":
                return self.send_json(self.server.publisher.recover_binding(self.server.store, sys.modules[__name__], payload))
            if route == "/api/publish-unbind":
                return self.send_json(self.server.publisher.unbind(self.server.store, sys.modules[__name__], payload))
            if route == "/api/publish-bind":
                return self.send_json(self.server.publisher.bind_existing(self.server.store, sys.modules[__name__], payload))
            if route == "/api/publish":
                try:
                    return self.send_json(self.server.publisher.start(
                        self.server.store, sys.modules[__name__], payload), 202)
                except workshop_publish.PublishError as error:
                    raise ApiError(error.message, error.status, error.code)
            if route == "/api/publish-cancel":
                try:
                    result = self.server.publisher.cancel((payload or {}).get('jobId'))
                except workshop_publish.PublishError as error:
                    raise ApiError(error.message, error.status, error.code)
                if result is None:
                    raise ApiError('未找到该发布任务。', 404, 'not_found')
                return self.send_json(result)
            if route == '/api/premises/references':
                return self.send_json(self.server.store.premise_references(payload))
            if route == "/api/export":
                return self.send_json(self.server.store.export_text(payload), 201)
            if route == "/api/open-export":
                return self.send_json(self.server.store.open_export(payload.get("name")))
            if route == "/api/ids/rename":
                return self.send_json(self.server.store.record_ids.rename(payload))
            if route == "/api/ids/undo":
                return self.send_json(self.server.store.record_ids.undo(payload))
            if route == "/api/ids/loose":
                return self.send_json(self.server.store.record_ids.loose(payload))
            if route == "/api/goals-save":
                import goal_workbench
                return self.send_json(save_review.perform(lambda value: goal_workbench.save(self.server.store, value, sys.modules[__name__]), payload, ApiError))
            if route == '/api/character-companion':
                from character_images import import_companion
                return self.send_json(import_companion(self.server.store,payload,sys.modules[__name__]))
            if route == "/api/character-image":
                import character_workbench
                return self.send_json(character_workbench.import_media(self.server.store, payload, sys.modules[__name__]))
            if route in ("/api/bench-link", "/api/bench-dialogue"):
                import bench_api
                change = bench_api.link if route.endswith("link") else bench_api.edit_dialogue
                return self.send_json(save_review.perform(lambda value: change(self.server.store, value, sys.modules[__name__]), payload, ApiError))
            if route == "/api/save-all":
                import save_all
                return self.send_json(save_all.run(self.server.store, payload, sys.modules[__name__]))
            if route == "/api/draft":
                import save_all
                return self.send_json(save_all.keep_draft(self.server.store, payload, sys.modules[__name__]))
            if route in ("/api/outline-check", "/api/outline-events"):
                import studio_outline
                return self.send_json(studio_outline.api(self.server.store, route.rsplit("-", 1)[1], payload, self.server.location_lock, ApiError))
            if route == "/api/bench-files-remove":
                import bench_api
                return self.send_json(bench_api.remove_files(self.server.store, payload, sys.modules[__name__]))
            if route == "/api/story/taken":
                import save_all
                return self.send_json(save_all.taken(self.server.store, payload, sys.modules[__name__]))
            if route == "/api/bench-new":
                import bench_api
                return self.send_json(bench_api.new_record(self.server.store, payload, sys.modules[__name__]), 201)
            if route == "/api/bench-talk-new":
                import bench_api
                return self.send_json(bench_api.new_talk(self.server.store, payload, sys.modules[__name__]))
            if route == "/api/desk-state":
                return self.send_json(self.server.desk_state.update(payload))
            if route == "/api/manifest-cover":
                store = self.server.store
                with store.lock:
                    project = store.project(payload.get('projectId'), writable=True)
                    revision = store.revision(project)
                    picture = Path(self.server.publisher.cover(store, sys.modules[__name__], payload)['previewPath']).read_bytes()
                    store.commit(project, {'preview.jpg': picture}, revision)
                    return self.send_json({'ok': True, 'revision': store.revision(project)})
            if route == "/api/manifest":
                return self.send_json(save_review.perform(self.server.store.manifest_save, payload, ApiError))
            if route in ('/api/config-check','/api/config-repair'):
                import config_doctor
                operation = config_doctor.check if route == '/api/config-check' else config_doctor.repair
                return self.send_json(operation(self.server.store,payload,sys.modules[__name__]))
            if route == "/api/json-source":
                return self.send_json(self.server.store.json_source(payload))
            if route == "/api/json-analyze":
                text = payload.get("text")
                if not isinstance(text, str) or len(text) > self.server.store.JSON_SOURCE_LIMIT:
                    raise ApiError("文本无效或超过 16 MB。", 413)
                result = analyze_json_text(text, repair=bool(payload.get("repair")))
                if payload.get("parse") and result.get("valid"):
                    result["value"] = json.loads(compatible_json(result.get("text", text)), strict=False)
                return self.send_json(result)
            if route == "/api/json-save":
                return self.send_json(save_review.perform(self.server.store.json_save, payload, ApiError))
            if route == "/api/audio-silence":
                return self.send_json(self.server.store.silent_bgm(payload), 201)
            if route == "/api/audio-import":
                return self.send_json(self.server.store.audio_import(payload), 201)
            if route == "/api/audio-refresh":
                return self.send_json(self.server.audio_resources.start(retry=True), 202)
            if route == "/api/resource-refresh":
                self.server.store._catalog_tried = None  # asked for by hand: tables that could not be read are tried again
                try:
                    if self.server.store.catalog_outdated(): self.server.prepare_game(tell=True)
                finally: started = self.server.resources.start(retry=True)
                return self.send_json(started, 202)
            if route == "/api/editor-music":
                import editor_music
                return self.send_json(editor_music.access(self.server.store,sys.modules[__name__],payload))
            if route == "/api/project-remove":
                import project_removal
                return self.send_json(project_removal.remove(self.server.store,payload,sys.modules[__name__]))
            if route == "/api/plugins":
                import plugin_mode
                return self.send_json(plugin_mode.save(self.server.store,payload,sys.modules[__name__]))
            if route == "/api/create":
                return self.send_json(self.server.store.create(payload.get("name")), 201)
            if route == "/api/copy":
                return self.send_json(self.server.store.duplicate(payload.get("projectId"), payload.get("name")), 201)
            if route == "/api/mods/merge-preview":
                import mod_merge
                return self.send_json(mod_merge.preview(self.server.store, payload.get("projectIds")))
            if route == "/api/mods/merge":
                import mod_merge
                return self.send_json(mod_merge.merge(self.server.store, payload.get("projectIds"), payload.get("choices"), payload.get("name") or ""), 201)
            if route == "/api/image-import":
                return self.send_json(self.server.store.import_field_image(payload), 201)
            raise ApiError("接口不存在。", 404)
        raise ApiError("请求方法不支持。", 405)

    def error_response(self, error, message, code, method):
        # Keep request bodies, headers and URL queries out of diagnostics.
        route = urllib.parse.urlsplit(self.path).path
        return self.server.error_logs.response(error, message, code, method + " " + route, (self.server.token,))

    def steady(self, method):
        """A file written by the game or another program while it is being read passes by itself: read again instead of failing."""
        for wait in (.06, .15, .4, None):
            try:
                return self.dispatch(method)
            except ApiError as error:
                if method != 'GET' or error.code != 'conflict' or wait is None:
                    raise
            time.sleep(wait)

    def handle_request(self, method):
        from project_preferences import ProjectSettingsBusy
        try:
            self.connection.settimeout(30)
            # Resolved image/audio paths remain valid during a location switch.
            # Do not hold the global location lock while streaming their bytes.
            route = urllib.parse.urlsplit(self.path).path
            if route == '/mcp' or route.startswith('/api/assistant'):
                import assistant
                return assistant.handle(self, method, route)
            # Update checks can spend tens of seconds waiting for GitHub. They use
            # only the updater's own state/lock, never the active game or mod store.
            # Keep them outside both store gates so editing and settings stay usable.
            update_independent = (method == 'GET' and route == '/api/updates'
                                  or method == 'POST' and route in {'/api/updates/check', '/api/updates/download', '/api/updates/old'})
            independent = method == 'GET' and (
                (not route.startswith('/api/') and route not in ('/', '/index.html'))
                or route in {'/api/assets', '/api/social-image', '/api/space-head', '/api/video-file', '/api/editor-music-file', '/api/asset-preview', '/api/preview-ui', '/api/minigame-image', '/api/talk-ui', '/api/cg-ui',
                             # Read-only listings that scan the disk: slow while the game cache is being written,
                             # they must not hold every other request (opening dialogue, saving) behind them.
                             '/api/ids', '/api/audio', '/api/desk-state', '/api/draft', '/api/social-emojis', '/api/workshop', '/api/workshop-tables'}
                or route.startswith('/api/bench'))
            independent = independent or method == 'POST' and route in {'/api/error-logs/window', '/api/save-all', '/api/draft', '/api/portrait-dimensions', '/api/desk-state', '/api/video-import', '/api/video-library-import', '/api/audio-import', '/api/asset-catalog-import', '/api/asset-library-import'}
            independent = independent or update_independent
            started = time.monotonic()
            tracked = route.startswith('/api/')
            if tracked: self.server.watchdog.begin(method, route)
            try:
                with nullcontext(lambda: None) if update_independent else self.server.project_request_gate.access(exclusive=method == "POST" and route == "/api/project-preferences") as self.leave_gate:
                    with nullcontext() if independent else self.server.location_lock:
                        acquired = time.monotonic()
                        if tracked: self.server.watchdog.running()
                        try:
                            with original_mode.scope(self.headers.get("X-Studio-Original-Project")):
                                self.steady(method)
                        finally:
                            finished = time.monotonic()
                            if finished - started > 2 and tracked:
                                self.server.error_logs.slow(method, route, acquired - started, finished - acquired)
            finally:
                if tracked: self.server.watchdog.end()
        except ProjectSettingsBusy as exc:
            self.send_json({"error": wording.told(exc), "code": "busy"}, 409)
        except (ApiError, workshop_publish.PublishError) as exc:
            try:
                diagnostic = exc.status >= 500 or isinstance(exc.__cause__ or exc.__context__, (OSError, json.JSONDecodeError))
                data = self.error_response(exc, exc.message, exc.code, method) if diagnostic else {"error": exc.message, "code": exc.code}
                if hasattr(exc, "warnings"): data["warnings"] = exc.warnings
                self.send_json(data, exc.status)
            except (BrokenPipeError, ConnectionResetError):
                pass
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError, socket.timeout):
            self.close_connection = True
        except PermissionError as exc:
            self.send_json(self.error_response(exc, "文件访问被拒绝，请检查访问权限：" + str(exc.filename or "当前模组目录"), "file_permission", method), 403)
        except OSError as exc:
            code = getattr(exc, 'winerror', None) or exc.errno
            detail = wording.told(exc) if not code and wording.HAN.search(str(exc)) else "文件访问失败：" + str(exc.filename or "模组或备份目录") + "。" + wording.why(exc) + ("（系统错误 " + str(code) + "）" if code else '') + '。'
            self.send_json(self.error_response(exc, detail, "file_unavailable", method), 422)
        except Exception as exc:
            try:
                cause = wording.why(exc, '')
                self.send_json(self.error_response(exc, "操作未完成：" + cause + "。" if cause else "操作未完成，请检查文件权限、配置格式或重新打开应用。", "internal_error", method), 500)
            except (BrokenPipeError, ConnectionResetError):
                pass

    def serve_one(self, method):
        self._body_consumed = False
        self.handle_request(method)

    def settle_body(self):
        # Keep-alive is only safe when this request's body was read completely. Some routes answer before
        # reading it (e.g. /api/updates/*, early errors); leftover bytes would become the start of the next
        # request on this connection. Discard a small unread body before responding; otherwise announce
        # that the connection closes so the client never sends another request on it.
        if getattr(self, "_body_consumed", True):
            return
        self._body_consumed = True
        if self.headers.get("Transfer-Encoding"):
            self.close_connection = True
            return
        try:
            length = int(self.headers.get("Content-Length", "0") or 0)
        except ValueError:
            self.close_connection = True
            return
        if 0 < length <= MAX_JSON:
            try:
                self.rfile.read(length)
            except OSError:
                self.close_connection = True
        elif length:
            self.close_connection = True

    def do_GET(self):
        self.server.store.talk_segments.request_context.trail = None
        self.serve_one("GET")

    def do_POST(self):
        context = self.server.store.talk_segments.request_context
        context.token = self.headers.get('X-Studio-Talk-Generation')
        context.advanced, context.trail = None, []
        try:
            self.serve_one("POST")
        finally:
            context.token = None
            context.advanced = None

    def do_OPTIONS(self):
        self.serve_one("OPTIONS")


def keep_compiled(folder):
    """An online update brings plain source files. Compile them once, well after the start, so that the next start is quick."""
    import importlib.util
    import py_compile
    time.sleep(40)
    for source in sorted(folder.glob('*.py')):
        target = Path(importlib.util.cache_from_source(str(source)))
        try:
            if not target.exists(): py_compile.compile(str(source), str(target), doraise=True, invalidation_mode=py_compile.PycInvalidationMode.TIMESTAMP)
        except (OSError, py_compile.PyCompileError): return
        time.sleep(.05)


def just_updated():
    """The first start of a version that has just been put in place, up to the moment its window is there."""
    identifier = os.environ.get('STUDIO_ACTIVE_UPDATE')
    if not identifier: return False
    from update_bootstrap import read_state
    state = read_state()
    return state.get('active') == identifier and bool(state.get('pending'))


def create_server(args):
    if just_updated():
        # The Mac client 2.0.0 takes its own restart for a crash and leaves the pages of the old version open, for good.
        # It loads them anew when the address is another one, and a new port is what makes it another page.
        os.environ.pop('STUDIO_SESSION_TOKEN', None); args.port = 0
    locations = None if any((args.game, args.mods, args.workshop)) else GameLocations(path=getattr(args, 'qa_location_settings', None))
    active = locations.active if locations else None
    fallback = settings_path().parent / "Unconfigured"
    # Without the game its data is missing, but the author's own mods can still be opened and edited.
    mods = active or (locations.orphaned() if locations else None)
    store = StudioStore(args.mods or (mods["mods"] if mods else fallback / "Mods" if locations else DEFAULT_MODS),
                        args.workshop or (active["workshop"] if active else fallback / "Workshop" if locations else DEFAULT_WORKSHOP),
                        args.game or (active["game"] if active else fallback / "Game" if locations else DEFAULT_GAME),
                        mods.get('extraMods', []) if mods else (), migrate_cache=False)
    server = StudioServer(("127.0.0.1", args.port), store, args.web_root, locations)
    server.unplaced = not (args.mods or mods)  # neither a game nor a folder with mods is known yet
    def warm_record_ids():
        # The first save that creates lines checks other mods for the same ids. Reading every mod's
        # story tables then made that save wait; read them once in the background after startup.
        time.sleep(20)
        try:
            store.record_ids.occupied(tables={'TalkCfg', 'OptionCfg', 'EvtCfg'}, include_catalog=False)
        except Exception:
            pass
    threading.Thread(target=warm_record_ids, daemon=True).start()
    # The tables are many small, long-lived objects without cycles. Looking through all of them again and again for
    # garbage cost a fifth of every large read; and a long computation should let short requests in more often.
    gc.set_threshold(50_000, 20, 50)
    sys.setswitchinterval(0.001)

    def warm_catalog():
        try:
            store.catalog()  # needed by the very first page: read it while the window is still opening
            gc.freeze()
        except Exception:
            pass  # reported by the request that needs it
    threading.Thread(target=warm_catalog, daemon=True).start()
    if os.environ.get('STUDIO_ACTIVE_UPDATE'):
        threading.Thread(target=keep_compiled, args=(Path(__file__).parent,), daemon=True).start()
    if getattr(sys, "frozen", False) and os.name == "nt":
        # Windows package root (next to 拾光工坊.exe): an install prompt users can hand to their AI assistant.
        import ai_guide
        threading.Thread(target=ai_guide.write_install_prompt, args=(Path(sys.executable).resolve().parent.parent, server.web_root), daemon=True).start()
    return server


def leave_with_the_window(server, every=3):
    """The desktop window starts this process. When it is gone without saying so, for example after a crash, nobody needs the service any more."""
    parent = os.getppid()

    def watch():
        while os.getppid() == parent:
            time.sleep(every)
        server.shutdown()
    if parent > 1:
        threading.Thread(target=watch, daemon=True).start()


def main():
    if '--voice-worker' in sys.argv[1:]:
        import assistant_voice
        return assistant_voice.worker(*sys.argv[-2:])
    # Stable entry for AI tools: installed clients start this module through their own launcher
    # (Windows: StudioEngine.exe --server-only, Mac: update_bootstrap.py), which already selects the
    # current update. So "--mcp"/"--cli" keep working across updates without a new client build.
    if "--mcp" in sys.argv[1:] or "--cli" in sys.argv[1:]:
        rest = [arg for arg in sys.argv[1:] if arg not in ("--mcp", "--cli")]
        if "--mcp" in sys.argv[1:]:
            import studio_mcp
            return studio_mcp.main(rest)
        import studio_cli
        raise SystemExit(studio_cli.main(rest))
    wording.arguments()
    parser = argparse.ArgumentParser(description="学生时代创作工坊本地服务")
    parser.add_argument("--port", type=int, default=0)
    parser.add_argument("--ready-file")
    parser.add_argument("--mods")
    parser.add_argument("--workshop")
    parser.add_argument("--game")
    parser.add_argument("--web-root")
    args = parser.parse_args()
    server = create_server(args)
    from error_logs import APP_VERSION
    ready = {"url": server.origin + "/#" + server.token, "port": server.server_port, "pid": os.getpid(), "version": APP_VERSION}
    if args.ready_file:
        destination = Path(args.ready_file).expanduser()
        atomic_write(destination, json_bytes(ready))
        os.chmod(destination, 0o600)
    else:
        print(json.dumps(ready), flush=True)
    try:
        # Windows timer wakeups cost more under WebView2+Python double runtime;
        # 0.5s only delays shutdown handshake, request latency is unchanged.
        if args.ready_file and os.name != 'nt':
            leave_with_the_window(server)
        server.serve_forever(poll_interval=0.5 if os.name == 'nt' else 0.25)
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
        if args.ready_file and os.name != 'nt':  # readers of the game's files do not outlive the window
            import portraits
            portraits.shutdown()
            if os.getpgrp() == os.getpid():
                signal.signal(signal.SIGTERM, signal.SIG_IGN)
                os.killpg(os.getpid(), signal.SIGTERM)
    if server.update_restart_requested:
        from update_bootstrap import RESTART_EXIT
        raise SystemExit(RESTART_EXIT)


if __name__ == "__main__":
    try:
        main()
    except Exception as error:
        ErrorLogs().write(error, operation="启动本地服务")
        raise
