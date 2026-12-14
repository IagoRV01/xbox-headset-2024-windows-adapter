#!/usr/bin/env python3
"""
Xbox Wireless Headset Chat-Mix Dial Companion (inspired by sponge/xbox-headset-chat-dial)
=========================================================================================
Monitors GIP AUDIO_CONTROL volume packets (CMD 0x08, subcommand 0x03) over USBPcap
for either the physical Xbox Wireless Adapter OR the virtual 045E:0B32 USB headset
exposed by the compatibility bridge, and dynamically cross-fades a voice chat app
(default: Discord.exe) against game/system audio via Windows Core Audio (pycaw).

Optional dependencies:
    pip install pycaw comtypes
Requires USBPcap (installed with Wireshark) in C:\\Program Files\\USBPcap\\USBPcapCMD.exe
"""
from __future__ import annotations

import argparse
import re
import subprocess
import sys
from pathlib import Path
from typing import Optional, Tuple

USBPCAP_CMD = Path(r"C:\Program Files\USBPcap\USBPcapCMD.exe")


def find_xbox_usbpcap_target(match_pattern: str = r"Xbox Wireless (Adapter|Headset)|Xbox Controller") -> Optional[Tuple[str, str, str]]:
    if not USBPCAP_CMD.exists():
        return None
    ifaces_out = subprocess.check_output([str(USBPCAP_CMD), "--extcap-interfaces"], text=True, errors="replace")
    for m in re.finditer(r"\{value=([^}]+)\}", ifaces_out):
        iface = m.group(1)
        cfg = subprocess.check_output([str(USBPCAP_CMD), "--extcap-interface", iface, "--extcap-config"], text=True, errors="replace")
        for line in cfg.splitlines():
            if re.search(match_pattern, line, re.IGNORECASE):
                dm = re.search(r"\{value=(\d+)\}\{display=([^}]+)\}", line)
                if dm:
                    return iface, dm.group(1), dm.group(2)
    return None


def extract_gip_audio_volume(chunk: bytes) -> Optional[Tuple[int, int, int]]:
    """
    Locate GIP AUDIO_CONTROL volume packet (cmd=0x08, opts=0x20, seq=any, len=0x08, subcmd=0x03).
    Layout (from xone/xonedo bus/protocol.c struct gip_pkt_audio_volume):
        [0x08, 0x20, seq, 0x08, 0x03, mute, out_vol(0-100), chat_mix(0-100), in_vol(0-100), ...]
    Returns (out_vol, chat_mix, in_vol) or None.
    """
    idx = 0
    while True:
        idx = chunk.find(b"\x08\x20", idx)
        if idx == -1 or idx + 10 > len(chunk):
            return None
        pkt_len = chunk[idx + 3]
        subcmd = chunk[idx + 4]
        if pkt_len == 0x08 and subcmd == 0x03:
            out_vol = chunk[idx + 6]
            chat_mix = chunk[idx + 7]
            in_vol = chunk[idx + 8]
            if out_vol <= 100 and chat_mix <= 100 and in_vol <= 100:
                if not (out_vol == 0 and chat_mix == 1):  # power-on sentinel
                    return out_vol, chat_mix, in_vol
        idx += 1


def apply_chat_mix(chat_mix: int, voice_app: str, dry_run: bool = False) -> None:
    chat_gain = 1.0 if chat_mix >= 50 else chat_mix / 50.0
    game_gain = 1.0 if chat_mix <= 50 else (100 - chat_mix) / 50.0
    if dry_run:
        print(f"[DRY-RUN] chat_mix={chat_mix:3d}% -> {voice_app}={chat_gain:.2f}, other_apps={game_gain:.2f}")
        return
    try:
        from pycaw.pycaw import AudioUtilities, ISimpleAudioVolume  # type: ignore
    except ImportError:
        print(f"[INFO] chat_mix={chat_mix}% (install pycaw to control Windows app volumes)", file=sys.stderr)
        return
    for session in AudioUtilities.GetAllSessions():
        if not session.Process:
            continue
        vol = session._ctl.QueryInterface(ISimpleAudioVolume)
        if session.Process.name().lower() == voice_app.lower():
            vol.SetMasterVolume(chat_gain, None)
        else:
            vol.SetMasterVolume(game_gain, None)


def main() -> int:
    parser = argparse.ArgumentParser(description="Xbox Wireless Headset Chat-Mix Dial Monitor")
    parser.add_argument("--app", default="Discord.exe", help="Voice chat executable name (default: Discord.exe)")
    parser.add_argument("--dry-run", action="store_true", help="Log dial updates without changing Windows mixer")
    parser.add_argument("--self-test", action="store_true", help="Verify GIP volume packet parser")
    args = parser.parse_args()

    if args.self_test:
        sample = b"\xaa\xbb\x08\x20\x05\x08\x03\x04\x50\x19\x64\x00\x00\x00"
        parsed = extract_gip_audio_volume(sample)
        assert parsed == (80, 25, 100), f"Unexpected parse: {parsed}"
        apply_chat_mix(parsed[1], args.app, dry_run=True)
        print("SELF-TEST PASSED: GIP AUDIO_CONTROL (0x08/0x03) dial decoder verified.")
        return 0

    target = find_xbox_usbpcap_target()
    if not target:
        print("ERROR: USBPcap not installed or no Xbox Wireless Adapter / Headset found.", file=sys.stderr)
        return 1
    iface, dev_id, dev_name = target
    print(f"Monitoring {dev_name} on {iface} (device {dev_id}) for {args.app}...")
    proc = subprocess.Popen(
        [str(USBPCAP_CMD), "--capture", "--extcap-interface", iface, "--fifo", "-", "--snaplen", "65535", "--devices", dev_id],
        stdout=subprocess.PIPE,
    )
    assert proc.stdout is not None
    last_mix = -1
    try:
        while True:
            data = proc.stdout.read(8192)
            if not data:
                break
            parsed = extract_gip_audio_volume(data)
            if parsed and parsed[1] != last_mix:
                last_mix = parsed[1]
                apply_chat_mix(last_mix, args.app, dry_run=args.dry_run)
    except KeyboardInterrupt:
        pass
    finally:
        proc.terminate()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
