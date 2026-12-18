# -*- coding: utf-8 -*-
"""
新版 Steam appinfo 分片缓存读写（appcache/appinfo/appinfo_XX.vdf，v42）

Steam 库里未安装 / 家庭库游戏的显示名来自这里。格式要点（参考 steam-cn 工作区整理）：
  文件头 11 个 u32（44 字节）：
    0 magic=0x0756442a, 4 universe, 8 shardIndex, 12 shardCount,
    16 appCount, 20 indexSize, 24 stringCount, 28 stringTableSize,
    32 dataSize, 36 crc32(index+stringTable), 40 crc32(header[:40])
  接着依次是 index（每条含 appid/dataOffset/dataSize 与 summary）、stringTable、data。
  data 每条 = 20 字节 SHA1 + binary KeyValues（0x08 结尾）。

改名要同时改 appinfo.common 下三个字段，否则 Steam 中文界面不显示或不按中文排序：
  name / sortas / name_localized.schinese
写入时重算每条 SHA1 和文件头两个 CRC32，否则 Steam 日志报 bad header CRC 并重下分片。
"""
import hashlib
import os
import struct
import zlib

MAGIC = b'*DV\x07'   # 0x0756442a 小端


def _read_cstr(buf, pos):
    end = buf.index(b'\x00', pos)
    return buf[pos:end], end + 1


def _parse_section(blob, pos, keys):
    """解析一段二进制 KV，返回 [(类型, 键索引, 值)]；0x08 表示该层结束"""
    entries = []
    while pos < len(blob):
        t = blob[pos]
        pos += 1
        if t == 0x08:
            return entries, pos
        if pos + 4 > len(blob):
            raise ValueError('truncated token')
        kidx = struct.unpack_from('<I', blob, pos)[0]
        pos += 4
        if t == 0x00:      # 嵌套 section
            sub, pos = _parse_section(blob, pos, keys)
            entries.append((0, kidx, sub))
        elif t == 0x01:    # 字符串（内联，NUL 结尾）
            end = blob.index(b'\x00', pos)
            entries.append((1, kidx, blob[pos:end]))
            pos = end + 1
        elif t in (0x02, 0x03, 0x04, 0x06):  # int32 / float / pointer / color
            entries.append((t, kidx, blob[pos:pos + 4]))
            pos += 4
        elif t == 0x05:    # wstring：u32 字符数 + UTF-16
            n = struct.unpack_from('<I', blob, pos)[0]
            entries.append((t, kidx, blob[pos + 4:pos + 4 + n * 2]))
            pos += 4 + n * 2
        elif t == 0x07:    # uint64
            entries.append((t, kidx, struct.unpack_from('<Q', blob, pos)[0]))
            pos += 8
        elif t == 0x0a:    # int64
            entries.append((t, kidx, struct.unpack_from('<q', blob, pos)[0]))
            pos += 8
        else:
            raise ValueError('unknown token 0x%02x' % t)
    raise ValueError('unexpected end of blob')


def _encode_section(entries):
    out = bytearray()
    for t, kidx, val in entries:
        out.append(t)
        out += struct.pack('<I', kidx)
        if t == 0x00:
            out += _encode_section(val)
            out.append(0x08)
        elif t == 0x01:
            out += val + b'\x00'
        elif t in (0x02, 0x03, 0x04, 0x06):
            out += val
        elif t == 0x05:
            out += struct.pack('<I', len(val) // 2)
            out += val
        elif t == 0x07:
            out += struct.pack('<Q', val)
        elif t == 0x0a:
            out += struct.pack('<q', val)
    return bytes(out)


def parse_shard(data):
    """解析单个 appinfo 分片；不是有效分片返回 None"""
    if len(data) < 44 or data[:4] != MAGIC:
        return None
    (num_apps, rec_size, num_keys, kt_size,
     kv_size) = struct.unpack_from('<5I', data, 16)
    rec_off = 44
    kt_off = rec_off + rec_size
    kv_off = kt_off + kt_size
    keys = [s.decode('utf-8', 'surrogateescape')
            for s in data[kt_off:kt_off + kt_size].split(b'\x00')[:-1]]
    records = []
    pos = rec_off
    for _ in range(num_apps):
        # 每条记录长度 = 记录头长度(偏移 12 处) + 16
        hdr_len = struct.unpack_from('<I', data, pos + 12)[0]
        raw = data[pos: pos + hdr_len + 16]
        pos += hdr_len + 16
        appid, off, size = struct.unpack_from('<3I', raw, 0)
        blob = data[kv_off + off: kv_off + off + size]
        tree, end_pos = _parse_section(blob, 20, keys)
        records.append({
            'raw': raw,
            'appid': appid,
            'off': off,
            'size': size,
            'tree': tree,
            'tail': blob[end_pos:],
        })
    return {
        'header': data[:44],
        'num_apps': num_apps,
        'rec_size': rec_size,
        'num_keys': num_keys,
        'keys': keys,
        'records': records,
    }


def encode_shard(shard):
    """按原格式重新编码分片：更新偏移/大小、SHA1、字符串表与两个 CRC32"""
    keys = shard['keys']
    kt = b''.join(k.encode('utf-8', 'surrogateescape') + b'\x00'
                  for k in keys)
    kv = bytearray()
    index = bytearray()
    for rec in shard['records']:
        kv_data = _encode_section(rec['tree']) + b'\x08' + rec.get('tail', b'')
        prefix = hashlib.sha1(kv_data).digest()
        raw = bytearray(rec['raw'])
        struct.pack_into('<I', raw, 4, len(kv))
        struct.pack_into('<I', raw, 8, len(prefix) + len(kv_data))
        index += raw
        kv += prefix + kv_data
    header = bytearray(shard['header'])
    struct.pack_into('<I', header, 24, len(keys))
    struct.pack_into('<I', header, 28, len(kt))
    struct.pack_into('<I', header, 32, len(kv))
    crc_index = zlib.crc32(bytes(index) + kt) & 0xFFFFFFFF
    struct.pack_into('<I', header, 36, crc_index)
    crc_header = zlib.crc32(bytes(header[:40])) & 0xFFFFFFFF
    struct.pack_into('<I', header, 40, crc_header)
    return bytes(header) + bytes(index) + kt + bytes(kv)


def _key_text(shard, kidx):
    keys = shard['keys']
    return keys[kidx] if kidx < len(keys) else ''


def _ensure_key(shard, name):
    """确保字符串表里有该键名；没有就追加到末尾，返回键索引"""
    keys = shard['keys']
    for i, k in enumerate(keys):
        if k == name:
            return i
    keys.append(name)
    return len(keys) - 1


def _find_entry(entries, shard, name):
    """返回 (下标, 类型, 键索引, 值)"""
    for idx, (t, kidx, val) in enumerate(entries):
        if _key_text(shard, kidx) == name:
            return idx, t, kidx, val
    return None


def _get_common(shard, rec):
    root = _find_entry(rec['tree'], shard, 'appinfo')
    if not root or root[1] != 0:
        return None
    common = _find_entry(root[3], shard, 'common')
    if not common or common[1] != 0:
        return None
    return common[3]


def _get_common_str(shard, rec, field):
    common = _get_common(shard, rec)
    if common is None:
        return ''
    ent = _find_entry(common, shard, field)
    if not ent or ent[1] != 1:
        return ''
    return ent[3].decode('utf-8', 'replace')


def get_name(shard, rec):
    return _get_common_str(shard, rec, 'name')


def get_schinese(shard, rec):
    """读取 name_localized.schinese（Steam 中文界面优先显示的本地化名）"""
    common = _get_common(shard, rec)
    if common is None:
        return ''
    loc = _find_entry(common, shard, 'name_localized')
    if not loc or loc[1] != 0:
        return ''
    ent = _find_entry(loc[3], shard, 'schinese')
    if not ent or ent[1] != 1:
        return ''
    return ent[3].decode('utf-8', 'replace')


def get_display_name(shard, rec):
    """Steam 中文界面实际显示的名字：优先 name_localized.schinese，否则 common.name"""
    return get_schinese(shard, rec) or get_name(shard, rec)


def get_type(shard, rec):
    return _get_common_str(shard, rec, 'type')


def _set_str(shard, container, field, text):
    """在 section 里设置字符串字段；不存在则追加"""
    kidx = _ensure_key(shard, field)
    value = text.encode('utf-8')
    for idx, (t, k, val) in enumerate(container):
        if k == kidx or _key_text(shard, k) == field:
            container[idx] = (1, k, value)
            return
    container.append((1, kidx, value))


def set_name(shard, rec, name):
    """改名：同时写 name、sortas、name_localized.schinese 三处"""
    common = _get_common(shard, rec)
    if common is None:
        return False
    _set_str(shard, common, 'name', name)
    _set_str(shard, common, 'sortas', name)
    loc = _find_entry(common, shard, 'name_localized')
    if loc is None:
        loc_key = _ensure_key(shard, 'name_localized')
        loc_entries = []
        common.append((0, loc_key, loc_entries))
    elif loc[1] == 0:
        loc_entries = loc[3]
    else:
        # 理论上不会出现；强制替换成嵌套段
        loc_entries = []
        common[loc[0]] = (0, loc[2], loc_entries)
    _set_str(shard, loc_entries, 'schinese', name)
    return True


def load_shards(steam_dir):
    """读取全部非空分片：[{path, filename, shard}]"""
    ad = os.path.join(steam_dir, 'appcache', 'appinfo')
    if not os.path.isdir(ad):
        return []
    out = []
    for fn in sorted(os.listdir(ad)):
        if not fn.lower().endswith('.vdf'):
            continue
        p = os.path.join(ad, fn)
        try:
            data = open(p, 'rb').read()
        except Exception:
            continue
        if len(data) <= 44:
            continue
        try:
            shard = parse_shard(data)
        except Exception:
            continue
        if shard:
            out.append({'path': p, 'filename': fn, 'shard': shard})
    return out


def read_apps(steam_dir):
    """返回 {appid: {'name': 显示名, 'type': 类型}}（读取失败返回空字典）"""
    apps = {}
    try:
        for item in load_shards(steam_dir):
            sh = item['shard']
            for rec in sh['records']:
                name = get_display_name(sh, rec)
                if name:
                    apps[rec['appid']] = {
                        'name': name,
                        'type': get_type(sh, rec),
                    }
    except Exception:
        pass
    return apps
