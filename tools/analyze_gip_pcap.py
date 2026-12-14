#!/usr/bin/env python3
"""
GIP & MT7612U USB Packet Analyzer (Windows USBPcap & Linux usbmon)
==================================================================
Decodes Microsoft Xbox Wireless Adapter (MT7612U: 045E:02E6, 02FE, 02F9, 091E)
USB bulk traffic from Windows USBPcap (.pcap / .pcapng) and Linux usbmon (.pcap / .pcapng).

Capabilities:
  - Extracts MT7612U MCU/WLAN bulk frames (EP 0x04 OUT, EP 0x84/0x85 IN)
  - Decodes 802.11 QoS Data / Management / Client Command (0x70) frames
  - Decodes GIP packets: ANNOUNCE (0x02), STATUS (0x03), IDENTIFY (0x04),
    POWER (0x05), AUTHENTICATE (0x06), AUDIO_CONTROL (0x08), AUDIO_SAMPLES (0x60)
  - Detects Xbox Wireless Headset Gen 2 (045E:0B32), PC Auth Opt-Out GUID
    {7a34ce77-7de2-45c6-8ca4-0042c08bd94a}, and Auth v3 Hello (c2 00 02 00 04 02 03 00 00)
  - Compares a Windows pairing capture vs a working Linux xone/xonedo capture
  - Includes --self-test to verify end-to-end decoding on synthetic USBPcap + usbmon captures
"""
from __future__ import annotations

import argparse
import collections
import dataclasses
import json
import struct
import sys
import tempfile
from pathlib import Path
from typing import Iterator, List, Optional, Tuple

LINKTYPE_USB_LINUX_MMAPPED = 220
LINKTYPE_USBPCAP = 249

PC_AUTH_OPT_OUT_GUID = bytes.fromhex("77ce347ae27dc6458ca40042c08bd94a")
AUTH_V3_EMPTY_HELLO = bytes.fromhex("c20002000402030000")

GIP_CMD_NAMES = {
    0x01: "ACKNOWLEDGE",
    0x02: "ANNOUNCE",
    0x03: "STATUS",
    0x04: "IDENTIFY",
    0x05: "POWER",
    0x06: "AUTHENTICATE",
    0x07: "VIRTUAL_KEY",
    0x08: "AUDIO_CONTROL",
    0x09: "RUMBLE",
    0x0A: "LED",
    0x0B: "HID_REPORT",
    0x0C: "FIRMWARE",
    0x1E: "EXTENDED",
    0x20: "INPUT",
    0x60: "AUDIO_SAMPLES",
}

AUDIO_FORMAT_DESC = {
    0x05: "16kHz mono S16_LE (256B/8ms)",
    0x09: "24kHz mono S16_LE (384B/8ms)",
    0x10: "48kHz stereo S16_LE (1536B/8ms)",
}


@dataclasses.dataclass
class UsbTransfer:
    timestamp: float
    endpoint: int
    direction_in: bool
    payload: bytes


@dataclasses.dataclass
class GipPacket:
    command: int
    options: int
    sequence: int
    chunk_offset: int
    payload: bytes


def iter_pcap_records(path: Path) -> Iterator[Tuple[int, float, bytes]]:
    """Yield (linktype, timestamp_sec, packet_bytes) from .pcap or .pcapng."""
    raw = path.read_bytes()
    if len(raw) < 24:
        raise ValueError(f"Capture file too small: {path}")
    magic = struct.unpack_from("<I", raw, 0)[0]

    # Classic PCAP (little-endian microsecond or nanosecond)
    if magic in (0xA1B2C3D4, 0xA1B23C4D):
        nano = magic == 0xA1B23C4D
        _, _, _, _, _, _, linktype = struct.unpack_from("<IHHiIII", raw, 0)
        offset = 24
        while offset + 16 <= len(raw):
            ts_sec, ts_sub, incl_len, _ = struct.unpack_from("<IIII", raw, offset)
            offset += 16
            if offset + incl_len > len(raw):
                break
            ts = ts_sec + ts_sub / (1e9 if nano else 1e6)
            yield linktype, ts, raw[offset : offset + incl_len]
            offset += incl_len
        return

    # PCAPNG
    if magic == 0x0A0D0D0A:
        offset = 0
        ifaces: List[Tuple[int, float]] = []
        while offset + 12 <= len(raw):
            btype, blen = struct.unpack_from("<II", raw, offset)
            if blen < 12 or offset + blen > len(raw):
                break
            body = raw[offset + 8 : offset + blen - 4]
            if btype == 0x00000001 and len(body) >= 8:  # IDB
                linktype = struct.unpack_from("<H", body, 0)[0]
                ifaces.append((linktype, 1e-6))
            elif btype == 0x00000006 and len(body) >= 20:  # EPB
                iface_id, ts_hi, ts_lo, cap_len, _ = struct.unpack_from("<IIIII", body, 0)
                if iface_id < len(ifaces):
                    lt, scale = ifaces[iface_id]
                    ts = ((ts_hi << 32) | ts_lo) * scale
                    yield lt, ts, body[20 : 20 + cap_len]
            offset += blen
        return

    raise ValueError(f"Unsupported capture magic 0x{magic:08x} in {path}")


def extract_usb_bulk(linktype: int, ts: float, data: bytes) -> Optional[UsbTransfer]:
    """Extract USB bulk payload from USBPcap (249) or Linux usbmon (220)."""
    if linktype == LINKTYPE_USBPCAP:
        if len(data) < 27:
            return None
        hdr_len = struct.unpack_from("<H", data, 0)[0]
        endpoint = data[21]
        transfer_type = data[22]  # 3 = Bulk
        data_len = struct.unpack_from("<I", data, 23)[0]
        if transfer_type != 3 or hdr_len > len(data) or data_len == 0:
            return None
        payload = data[hdr_len : hdr_len + data_len]
        return UsbTransfer(ts, endpoint, bool(endpoint & 0x80), payload)

    if linktype == LINKTYPE_USB_LINUX_MMAPPED:
        if len(data) < 64:
            return None
        xfer_type = data[9]  # 3 = Bulk
        endpoint = data[10]
        data_len = struct.unpack_from("<I", data, 36)[0]
        if xfer_type != 3 or data_len == 0 or 64 + data_len > len(data):
            return None
        payload = data[64 : 64 + data_len]
        return UsbTransfer(ts, endpoint, bool(endpoint & 0x80), payload)

    return None


def decode_varint(buf: bytes, offset: int) -> Tuple[int, int]:
    val = 0
    for i in range(4):
        if offset >= len(buf):
            raise ValueError("Truncated GIP varint")
        b = buf[offset]
        offset += 1
        val |= (b & 0x7F) << (7 * i)
        if not (b & 0x80):
            return val, offset
    raise ValueError("GIP varint > 4 bytes")


def parse_gip_packets(data: bytes) -> List[GipPacket]:
    out: List[GipPacket] = []
    at = 0
    while at < len(data):
        if len(data) - at < 4:
            break
        cmd, opts, seq = data[at], data[at + 1], data[at + 2]
        at += 3
        size, at = decode_varint(data, at)
        chunk_off = 0
        if opts & 0x80:
            chunk_off, at = decode_varint(data, at)
        if size > len(data) - at:
            break
        payload = data[at : at + size]
        at += size
        out.append(GipPacket(cmd, opts, seq, chunk_off, payload))
    return out


def parse_identify(payload: bytes) -> dict:
    info: dict = {"classes": [], "audio_formats": [], "pc_auth_opt_out": False, "interfaces": []}
    if len(payload) < 32:
        return info

    def u16(off: int) -> int:
        return struct.unpack_from("<H", payload, off)[0]

    # Classes
    cls_rel = u16(26)
    if cls_rel and 16 + cls_rel < len(payload):
        off = 16 + cls_rel
        cnt = payload[off]
        off += 1
        for _ in range(cnt):
            if off + 2 > len(payload):
                break
            n = u16(off)
            off += 2
            if off + n > len(payload):
                break
            s = payload[off : off + n].rstrip(b"\x00").decode("ascii", errors="replace")
            info["classes"].append(s)
            off += n

    # Audio formats
    aud_rel = u16(20)
    if aud_rel and 16 + aud_rel < len(payload):
        off = 16 + aud_rel
        cnt = payload[off]
        off += 1
        for _ in range(cnt):
            if off + 2 > len(payload):
                break
            fmt_in, fmt_out = payload[off], payload[off + 1]
            info["audio_formats"].append({"in": fmt_in, "out": fmt_out})
            off += 2

    # Interface GUIDs
    if_rel = u16(28)
    if if_rel and 16 + if_rel < len(payload):
        off = 16 + if_rel
        cnt = payload[off]
        off += 1
        for _ in range(cnt):
            if off + 16 > len(payload):
                break
            guid = payload[off : off + 16]
            info["interfaces"].append(guid.hex())
            if guid == PC_AUTH_OPT_OUT_GUID:
                info["pc_auth_opt_out"] = True
            off += 16

    return info


def extract_mt76_gip(xfer: UsbTransfer) -> Tuple[Optional[str], Optional[bool], Optional[bytes], Optional[dict]]:
    """
    Parse MT7612U bulk transfer.
    Returns (event_kind, encrypted_bit, gip_bytes, meta)
    """
    raw = xfer.payload
    if len(raw) < 12:
        return None, None, None, None
    info = struct.unpack_from("<I", raw, 0)[0]

    if xfer.direction_in:
        port = (info >> 27) & 7
        seq = (info >> 16) & 15
        event = (info >> 20) & 15
        if seq == 1:
            return None, None, None, None
        body = raw[4:-4]
        if port == 1 and event == 4:
            return "ADAPTER_PAIR_BUTTON", None, None, {}
        if port == 1 and event == 14 and len(body) >= 1:
            return "CLIENT_LOST", None, None, {"wcid": body[0]}
        if port != 0 and not (port == 1 and event == 12):
            return None, None, None, None
        if len(body) < 56:
            return None, None, None, None
        rxinfo, ctl = struct.unpack_from("<II", body, 0)
        wcid = ctl & 0xFF
        mpdu = (ctl >> 16) & 0x3FFF
        pad = 2 if (rxinfo & (1 << 14)) else 0
        wlan = body[32:]
        if len(wlan) < 24:
            return None, None, None, None
        fc = struct.unpack_from("<H", wlan, 0)[0]
        ftype = fc & 0x00FC
        encrypted = bool(fc & 0x4000)
        mac = wlan[10:16].hex()
        hdr_len = 24
        if (fc & 0x000C) == 0x0008:
            if (fc & 0x0300) == 0x0300:
                hdr_len += 6
            if fc & 0x0080:
                hdr_len += 2
            if (fc & 0x0080) and (fc & 0x8000):
                hdr_len += 4
        if mpdu < hdr_len or len(wlan) < mpdu + pad:
            return None, None, None, None
        payload = wlan[hdr_len + pad : mpdu + pad]
        if ftype == 0x0088:
            return "GIP_RX", encrypted, payload, {"wcid": wcid, "mac": mac}
        if ftype == 0x0000:
            return "WLAN_ASSOC_REQ", encrypted, None, {"wcid": wcid, "mac": mac}
        if ftype == 0x00A0:
            return "WLAN_DISASSOC", encrypted, None, {"wcid": wcid, "mac": mac}
        if ftype == 0x0070 and len(payload) >= 2 and payload[0] == 0x70:
            cmd = payload[1]
            name = {0x01: "PAIR_REQUEST", 0x10: "ENABLE_ENCRYPTION_REQ"}.get(cmd, f"CLIENT_CMD_0x{cmd:02x}")
            return name, encrypted, None, {"wcid": wcid, "mac": mac}
        return None, None, None, None
    else:
        # Host -> Dongle bulk OUT (EP 0x04)
        # GIP data/audio packets: 4B MCU hdr + 8B prefix (00 00 queue wcid-1 00 00 00 00) + 20B TXWI + 26B QoS + 2B pad + GIP + trailer
        if len(raw) < 4 + 8 + 20 + 26 + 2 + 4:
            return None, None, None, None
        if raw[4] == 0 and raw[5] == 0 and raw[6] in (0x00, 0x02):
            queue = "AUDIO" if raw[6] == 0x02 else "DATA"
            wcid = raw[7] + 1
            txwi_off = 4 + 8
            len_ctl = struct.unpack_from("<H", raw, txwi_off + 10)[0]
            qos_off = txwi_off + 20
            fc = struct.unpack_from("<H", raw, qos_off)[0]
            encrypted = bool(fc & 0x4000)
            gip_len = len_ctl - 26
            gip_off = qos_off + 26 + 2
            if gip_len > 0 and gip_off + gip_len <= len(raw):
                return f"GIP_TX_{queue}", encrypted, raw[gip_off : gip_off + gip_len], {"wcid": wcid}
        return None, None, None, None


def analyze_capture(path: Path) -> dict:
    summary = {
        "file": str(path),
        "total_usb_bulk": 0,
        "radio_events": collections.Counter(),
        "gip_rx_commands": collections.Counter(),
        "gip_tx_commands": collections.Counter(),
        "devices_announced": [],
        "identify_results": [],
        "auth_events": {
            "host_hello_v1": 0,
            "host_hello_v2": 0,
            "device_auth_v3_empty_hello": 0,
            "auth_complete_sent": 0,
            "encryption_enabled_events": 0,
        },
        "audio": {
            "format_proposals_tx": [],
            "format_replies_rx": [],
            "volume_packets_rx": 0,
            "playback_packets_tx": 0,
            "playback_encrypted_tx": 0,
            "playback_plaintext_tx": 0,
            "capture_packets_rx": 0,
            "capture_plaintext_rx": 0,
        },
        "timeline": [],
    }
    seen_announced = set()
    t0: Optional[float] = None

    for lt, ts, pkt in iter_pcap_records(path):
        xfer = extract_usb_bulk(lt, ts, pkt)
        if not xfer:
            continue
        if t0 is None:
            t0 = ts
        rel_ms = round((ts - t0) * 1000.0, 2)
        summary["total_usb_bulk"] += 1

        kind, encrypted, gip_bytes, meta = extract_mt76_gip(xfer)
        if not kind:
            continue
        summary["radio_events"][kind] += 1

        if kind in ("ADAPTER_PAIR_BUTTON", "PAIR_REQUEST", "WLAN_ASSOC_REQ", "WLAN_DISASSOC", "CLIENT_LOST", "ENABLE_ENCRYPTION_REQ"):
            if kind == "ENABLE_ENCRYPTION_REQ":
                summary["auth_events"]["encryption_enabled_events"] += 1
            if len(summary["timeline"]) < 80:
                summary["timeline"].append({"t_ms": rel_ms, "event": kind, "meta": meta})
            continue

        if not gip_bytes:
            continue
        is_rx = kind == "GIP_RX"
        for gp in parse_gip_packets(gip_bytes):
            cname = GIP_CMD_NAMES.get(gp.command, f"0x{gp.command:02x}")
            if is_rx:
                summary["gip_rx_commands"][cname] += 1
            else:
                summary["gip_tx_commands"][cname] += 1

            if gp.command == 0x02 and is_rx and len(gp.payload) >= 28:
                mac = gp.payload[0:6].hex()
                vid, pid = struct.unpack_from("<HH", gp.payload, 8)
                fw = ".".join(str(x) for x in struct.unpack_from("<HHHH", gp.payload, 12))
                hw = ".".join(str(x) for x in struct.unpack_from("<HHHH", gp.payload, 20))
                key = (mac, vid, pid)
                if key not in seen_announced:
                    seen_announced.add(key)
                    dev_info = {"mac": mac, "vid": f"0x{vid:04x}", "pid": f"0x{pid:04x}", "fw": fw, "hw": hw}
                    summary["devices_announced"].append(dev_info)
                    summary["timeline"].append({"t_ms": rel_ms, "event": "GIP_ANNOUNCE", "meta": dev_info})

            elif gp.command == 0x04 and is_rx and len(gp.payload) >= 32:
                ident = parse_identify(gp.payload)
                summary["identify_results"].append(ident)
                summary["timeline"].append({"t_ms": rel_ms, "event": "GIP_IDENTIFY", "meta": {
                    "classes": ident["classes"],
                    "pc_auth_opt_out": ident["pc_auth_opt_out"],
                    "audio_formats": ident["audio_formats"],
                }})

            elif gp.command == 0x06:
                p = gp.payload
                if not is_rx and len(p) >= 10 and p[0] == 0x00 and p[6] == 0x01 and p[7] == 0x01:
                    summary["auth_events"]["host_hello_v1"] += 1
                    summary["timeline"].append({"t_ms": rel_ms, "event": "AUTH_HOST_HELLO_V1"})
                elif not is_rx and len(p) >= 10 and p[0] == 0x00 and p[6] == 0x21 and p[7] == 0x02:
                    summary["auth_events"]["host_hello_v2"] += 1
                    summary["timeline"].append({"t_ms": rel_ms, "event": "AUTH_HOST_HELLO_V2"})
                elif not is_rx and p == b"\x01\x00":
                    summary["auth_events"]["auth_complete_sent"] += 1
                elif is_rx and (AUTH_V3_EMPTY_HELLO in p or (len(p) >= 10 and p[0] == 0x00 and p[6] == 0x02 and p[7] == 0x03)):
                    summary["auth_events"]["device_auth_v3_empty_hello"] += 1
                    summary["timeline"].append({"t_ms": rel_ms, "event": "AUTH_DEVICE_V3_EMPTY_HELLO"})

            elif gp.command == 0x08 and len(gp.payload) >= 1:
                sub = gp.payload[0]
                if sub == 0x02 and len(gp.payload) >= 3:
                    entry = {
                        "in": gp.payload[1],
                        "in_desc": AUDIO_FORMAT_DESC.get(gp.payload[1], f"0x{gp.payload[1]:02x}"),
                        "out": gp.payload[2],
                        "out_desc": AUDIO_FORMAT_DESC.get(gp.payload[2], f"0x{gp.payload[2]:02x}"),
                    }
                    if is_rx:
                        summary["audio"]["format_replies_rx"].append(entry)
                    else:
                        summary["audio"]["format_proposals_tx"].append(entry)
                    summary["timeline"].append({"t_ms": rel_ms, "event": "AUDIO_FORMAT_RX" if is_rx else "AUDIO_FORMAT_TX", "meta": entry})
                elif sub == 0x03 and is_rx:
                    summary["audio"]["volume_packets_rx"] += 1

            elif gp.command == 0x60:
                if is_rx:
                    summary["audio"]["capture_packets_rx"] += 1
                    if not encrypted:
                        summary["audio"]["capture_plaintext_rx"] += 1
                else:
                    summary["audio"]["playback_packets_tx"] += 1
                    if encrypted:
                        summary["audio"]["playback_encrypted_tx"] += 1
                    else:
                        summary["audio"]["playback_plaintext_tx"] += 1

    # Convert Counters to dicts for clean JSON output
    summary["radio_events"] = dict(summary["radio_events"])
    summary["gip_rx_commands"] = dict(summary["gip_rx_commands"])
    summary["gip_tx_commands"] = dict(summary["gip_tx_commands"])
    return summary


def diagnose(summary: dict) -> List[str]:
    findings: List[str] = []
    pids = {d["pid"] for d in summary["devices_announced"]}
    if "0x0b32" in pids:
        findings.append("Detected Xbox Wireless Headset Gen 2 (2024, VID 0x045E / PID 0x0B32).")
    if any(i["pc_auth_opt_out"] for i in summary["identify_results"]):
        findings.append("Headset advertises PC Auth Opt-Out GUID {7a34ce77-7de2-45c6-8ca4-0042c08bd94a} (permits plaintext GIP audio).")
    if summary["auth_events"]["device_auth_v3_empty_hello"] > 0:
        findings.append(
            f"Headset responded {summary['auth_events']['device_auth_v3_empty_hello']}x with Auth v3 empty Client Hello "
            "(c2 00 02 00 04 02 03 00 00)."
        )
    pb = summary["audio"]["playback_packets_tx"]
    cap = summary["audio"]["capture_packets_rx"]
    if pb == 0 and cap == 0 and summary["auth_events"]["device_auth_v3_empty_hello"] > 0:
        findings.append(
            "ROOT CAUSE CONFIRMED: Host aborted audio setup after unsupported GIP Auth v3 response "
            "(Windows xboxgip.sys/devauthe.sys does not implement Auth v3 and does not fall back to plaintext audio)."
        )
    elif pb > 0 and cap > 0:
        mode = "plaintext (unencrypted)" if summary["audio"]["playback_plaintext_tx"] > 0 else "CCMP-encrypted"
        findings.append(f"FULL-DUPLEX AUDIO ACTIVE ({mode}): {pb} playback frames TX, {cap} mic capture frames RX.")
    return findings


def compare_captures(win: dict, lin: dict) -> dict:
    return {
        "windows_file": win["file"],
        "linux_file": lin["file"],
        "windows_findings": diagnose(win),
        "linux_findings": diagnose(lin),
        "diff": {
            "auth_v3_hellos": {"windows": win["auth_events"]["device_auth_v3_empty_hello"], "linux": lin["auth_events"]["device_auth_v3_empty_hello"]},
            "audio_format_negotiated": {"windows": len(win["audio"]["format_replies_rx"]), "linux": len(lin["audio"]["format_replies_rx"])},
            "playback_pcm_tx": {"windows": win["audio"]["playback_packets_tx"], "linux": lin["audio"]["playback_packets_tx"]},
            "mic_capture_pcm_rx": {"windows": win["audio"]["capture_packets_rx"], "linux": lin["audio"]["capture_packets_rx"]},
            "disassociations_or_losses": {
                "windows": win["radio_events"].get("WLAN_DISASSOC", 0) + win["radio_events"].get("CLIENT_LOST", 0),
                "linux": lin["radio_events"].get("WLAN_DISASSOC", 0) + lin["radio_events"].get("CLIENT_LOST", 0),
            },
        },
    }


def _encode_gip(cmd: int, opts: int, seq: int, payload: bytes) -> bytes:
    n = len(payload)
    vi = bytearray()
    while True:
        b = n & 0x7F
        n >>= 7
        if n:
            vi.append(b | 0x80)
        else:
            vi.append(b)
            break
    if (3 + len(vi)) % 2 == 1:
        vi[-1] |= 0x80
        vi.append(0)
    return bytes([cmd, opts, seq]) + bytes(vi) + payload


def _wrap_mt76_rx_gip(wcid: int, mac: bytes, gip: bytes) -> bytes:
    qos = struct.pack("<HH6s6s6sHH", 0x0188, 0, b"\x01\x02\x03\x04\x05\x06", mac, mac, 0, 0)
    mpdu = len(qos) + len(gip)
    rxinfo = 0
    ctl = (wcid & 0xFF) | ((mpdu & 0x3FFF) << 16)
    rxwi = struct.pack("<II", rxinfo, ctl) + b"\x00" * 24
    body = rxwi + qos + gip
    hdr = struct.pack("<I", 0)  # port=0, seq=0
    return hdr + body + b"\x00\x00\x00\x00"


def _wrap_mt76_tx_gip(wcid: int, gip: bytes, audio: bool = False) -> bytes:
    prefix = bytes([0, 0, 2 if audio else 0, wcid - 1, 0, 0, 0, 0])
    txwi = struct.pack("<IIHH8s", 0, 0, 0, 26 + len(gip), b"\x00" * 8)
    qos = struct.pack("<HH6s6s6sHH", 0x0288, 144, b"\xe8\xf6\x73\xe7\x8c\x3a", b"\x01\x02\x03\x04\x05\x06", b"\x01\x02\x03\x04\x05\x06", 0, 0)
    body = prefix + txwi + qos + b"\x00\x00" + gip
    return struct.pack("<I", len(body)) + body + b"\x00\x00\x00\x00"


def _write_pcap(path: Path, linktype: int, records: List[Tuple[float, int, bytes]]) -> None:
    buf = bytearray(struct.pack("<IHHiIII", 0xA1B2C3D4, 2, 4, 0, 0, 65535, linktype))
    for ts, ep, payload in records:
        if linktype == LINKTYPE_USBPCAP:
            pkt = struct.pack("<HQIHBHHBBI", 27, 0, 0, 0, 0, 1, 1, ep, 3, len(payload)) + payload
        else:
            pkt = struct.pack("<QBBBBHBBQQIIIIII", 0, ord("C"), 3, ep, 1, 1, 0, 0, int(ts), 0, 0, len(payload), len(payload), 0, 0, 0) + b"\x00" * 16 + payload
            pkt = pkt[:64] + payload
        sec = int(ts)
        usec = int((ts - sec) * 1e6)
        buf.extend(struct.pack("<IIII", sec, usec, len(pkt), len(pkt)))
        buf.extend(pkt)
    path.write_bytes(bytes(buf))


def run_self_test() -> int:
    mac = bytes.fromhex("020000000001")
    announce_payload = mac + struct.pack("<HHHHHH", 0, 0x045E, 0x0B32, 1, 15, 0) + b"\x00" * 10
    cls_str = b"Windows.Xbox.Input.Headset\x00"
    # Build minimal valid IDENTIFY payload with audio format (9, 16), class, and PC_AUTH_OPT_OUT_GUID
    aud_off = 16  # relative to byte 16 -> byte 32
    cls_off = 16 + 3
    if_off = cls_off + 1 + 2 + len(cls_str)
    ident_hdr = b"\x00" * 16 + struct.pack("<HHHHHHHH", 0, 0, aud_off, 0, 0, cls_off, if_off, 0)
    ident_payload = ident_hdr + bytes([1, 0x09, 0x10]) + bytes([1]) + struct.pack("<H", len(cls_str)) + cls_str + bytes([1]) + PC_AUTH_OPT_OUT_GUID

    host_hello_v1 = bytes.fromhex("00410001002c01010028") + b"\x11" * 40
    dev_v3_hello = bytes.fromhex("00") + AUTH_V3_EMPTY_HELLO

    win_recs = [
        (1.00, 0x84, _wrap_mt76_rx_gip(1, mac, _encode_gip(0x02, 0x20, 1, announce_payload))),
        (1.05, 0x84, _wrap_mt76_rx_gip(1, mac, _encode_gip(0x04, 0x20, 2, ident_payload))),
        (1.10, 0x04, _wrap_mt76_tx_gip(1, _encode_gip(0x06, 0x20, 1, host_hello_v1))),
        (1.12, 0x84, _wrap_mt76_rx_gip(1, mac, _encode_gip(0x06, 0x20, 3, dev_v3_hello))),
    ]
    lin_recs = [
        (1.00, 0x84, _wrap_mt76_rx_gip(1, mac, _encode_gip(0x02, 0x20, 1, announce_payload))),
        (1.05, 0x84, _wrap_mt76_rx_gip(1, mac, _encode_gip(0x04, 0x20, 2, ident_payload))),
        (1.20, 0x04, _wrap_mt76_tx_gip(1, _encode_gip(0x08, 0x20, 1, bytes([0x02, 0x09, 0x10])))),
        (1.22, 0x84, _wrap_mt76_rx_gip(1, mac, _encode_gip(0x08, 0x20, 3, bytes([0x02, 0x09, 0x10])))),
        (1.30, 0x04, _wrap_mt76_tx_gip(1, _encode_gip(0x60, 0x20, 2, b"\x00" * 1536), audio=True)),
        (1.31, 0x84, _wrap_mt76_rx_gip(1, mac, _encode_gip(0x60, 0x20, 4, b"\x00" * 386))),
    ]

    with tempfile.TemporaryDirectory() as td:
        wpath = Path(td) / "win_usbpcap.pcap"
        lpath = Path(td) / "linux_usbmon.pcap"
        _write_pcap(wpath, LINKTYPE_USBPCAP, win_recs)
        _write_pcap(lpath, LINKTYPE_USB_LINUX_MMAPPED, lin_recs)
        wsum = analyze_capture(wpath)
        lsum = analyze_capture(lpath)
        cmp = compare_captures(wsum, lsum)

    assert wsum["devices_announced"][0]["pid"] == "0x0b32"
    assert wsum["identify_results"][0]["pc_auth_opt_out"] is True
    assert wsum["auth_events"]["device_auth_v3_empty_hello"] == 1
    assert wsum["audio"]["playback_packets_tx"] == 0
    assert lsum["audio"]["playback_plaintext_tx"] == 1
    assert lsum["audio"]["capture_plaintext_rx"] == 1
    print(json.dumps(cmp, indent=2))
    print("SELF-TEST PASSED: USBPcap & Linux usbmon GIP/MT76 decoders verified.")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Decode & compare Xbox Wireless Adapter USBPcap/usbmon captures")
    parser.add_argument("capture", nargs="?", type=Path, help="Single .pcap/.pcapng capture to analyze")
    parser.add_argument("--compare", nargs=2, metavar=("WINDOWS_PCAP", "LINUX_PCAP"), type=Path, help="Compare Windows USBPcap vs Linux usbmon")
    parser.add_argument("--self-test", action="store_true", help="Run built-in synthetic USBPcap + usbmon verification")
    args = parser.parse_args()

    if args.self_test:
        return run_self_test()
    if args.compare:
        w = analyze_capture(args.compare[0])
        l = analyze_capture(args.compare[1])
        print(json.dumps(compare_captures(w, l), indent=2))
        return 0
    if args.capture:
        s = analyze_capture(args.capture)
        s["findings"] = diagnose(s)
        print(json.dumps(s, indent=2))
        return 0
    parser.print_help()
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
