"""AMD sysfs VRAM monitor: fake /sys/class/drm trees.

The monitor must name known cards, dedupe card*/renderD* pairs that
point at one PCI device, and skip cards without usable telemetry.
"""

import os

from app.compute_resources import (
    ComputeResourceUnavailable,
    LinuxAmdSysfsResourceMonitor,
)


def _card(root, name, vendor, device_id, total=None, used=None):
    device = root / name / "device"
    device.mkdir(parents=True)
    (device / "vendor").write_text(vendor + "\n")
    (device / "device").write_text(device_id + "\n")
    if total is not None:
        (device / "mem_info_vram_total").write_text(str(total) + "\n")
        (device / "mem_info_vram_used").write_text(str(used) + "\n")
    return device


def test_radeon_vii_named_and_measured(tmp_path):
    drm = tmp_path / "drm"
    card = _card(
        drm,
        "card1",
        "0x1002",
        "0x66af",
        total=17163091968,
        used=13130592256,
    )
    # renderD node pointing at the same device dir (dedupe check).
    render = drm / "renderD129"
    render.mkdir()
    os.symlink(card.resolve(), render / "device")

    snaps = LinuxAmdSysfsResourceMonitor(drm_root=drm).snapshots()

    assert len(snaps) == 1
    snap = snaps[0]
    assert snap.display_name == "AMD Radeon VII"
    assert snap.resource_id.startswith("amd:")
    assert snap.total_vram_bytes == 17163091968
    assert snap.free_vram_bytes == 17163091968 - 13130592256


def test_non_amd_and_telemetry_less_cards_skipped(tmp_path):
    drm = tmp_path / "drm"
    _card(drm, "card0", "0x10de", "0x2204", total=1, used=1)
    _card(drm, "card2", "0x1002", "0x9999")  # no vram files

    snaps = LinuxAmdSysfsResourceMonitor(drm_root=drm).snapshots()
    assert snaps == ()


def test_unknown_amd_id_gets_generic_name(tmp_path):
    drm = tmp_path / "drm"
    _card(
        drm,
        "card3",
        "0x1002",
        "0x74a1",
        total=8 * 2**30,
        used=2**30,
    )

    snaps = LinuxAmdSysfsResourceMonitor(drm_root=drm).snapshots()
    assert len(snaps) == 1
    assert snaps[0].display_name == "AMD GPU 0x74a1"


def test_snapshot_requires_exactly_one(tmp_path):
    drm = tmp_path / "drm"
    monitor = LinuxAmdSysfsResourceMonitor(drm_root=drm)
    try:
        monitor.snapshot()
    except ComputeResourceUnavailable:
        pass
    else:
        raise AssertionError("expected ComputeResourceUnavailable")
