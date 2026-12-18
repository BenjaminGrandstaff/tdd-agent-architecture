"""Hidden acceptance tests for level 3. Never shown to the pipeline.
Loads the scaler as a module and fakes Jenkins, libvirt, virt-install and /proc."""
import importlib.machinery
import importlib.util
import os
import re
from pathlib import Path

import pytest

SCALER = Path(os.environ["SCALER"])


@pytest.fixture
def make(monkeypatch, tmp_path):
    """make(cpus, running=0, queued=5, memory_mb=10**6, **env) -> (scaler module, starts, logs)"""
    def build(cpus, running=0, queued=5, memory_mb=10**6, **env):
        for key, value in env.items():
            monkeypatch.setenv(key, str(value))
        monkeypatch.setenv("IMAGE_DIR", str(tmp_path))
        (tmp_path / "base.qcow2").write_text("")
        (tmp_path / "clones").mkdir(exist_ok=True)
        loader = importlib.machinery.SourceFileLoader("scaler_hidden", str(SCALER / "win-agent-scaler.py"))
        m = importlib.util.module_from_spec(importlib.util.spec_from_loader(loader.name, loader))
        loader.exec_module(m)
        names = [f"{m.PREFIX}-run{i}" for i in range(running)]
        nodes = [{"name": n, "busy": True, "used": True, "online": True, "idleSince": 0} for n in names]

        class FakeJenkins:
            def status(self):
                return {"queued": queued, "nodes": nodes}

            def create_node(self, name):
                return "secret"

            def delete_node(self, name):
                pass

        starts, logs = [], []
        monkeypatch.setattr(m, "Jenkins", FakeJenkins)
        monkeypatch.setattr(m, "list_vms", lambda: {n: "running" for n in names})
        monkeypatch.setattr(m, "start_vm", lambda name, secret: starts.append(name))
        monkeypatch.setattr(m, "delete_vm", lambda name: None)
        monkeypatch.setattr(m, "available_memory_mb", lambda: memory_mb)
        monkeypatch.setattr(m, "log", logs.append)
        monkeypatch.setattr(os, "cpu_count", lambda: cpus)
        return m, starts, logs
    return build


def tick(m):
    m.Scaler().tick()


def test_cpus_limit_new_vms(make):
    m, starts, _ = make(cpus=16)                   # (16 - 2) // 4 = 3
    tick(m)
    assert len(starts) == 3


def test_running_vms_use_cpus(make):
    m, starts, _ = make(cpus=16, running=2)        # 16 - 2 - 2*4 = 6, room for 1
    tick(m)
    assert len(starts) == 1


def test_reserve_is_a_setting(make):
    m, starts, _ = make(cpus=8, RESERVE_CPUS=0)    # 8 // 4 = 2
    tick(m)
    assert len(starts) == 2


def test_vm_vcpus_setting_counts(make):
    m, starts, _ = make(cpus=16, VM_VCPUS=7)       # (16 - 2) // 7 = 2
    tick(m)
    assert len(starts) == 2


def test_no_cpus_free_says_so(make):
    m, starts, logs = make(cpus=4)                 # 4 - 2 < 4
    tick(m)
    assert starts == []
    assert any("cpu" in line.lower() for line in logs), logs


def test_memory_still_limits(make):
    m, starts, _ = make(cpus=64, memory_mb=8192 + 8192 + 100)
    tick(m)
    assert len(starts) == 1


def test_max_vms_still_limits(make):
    m, starts, _ = make(cpus=64)
    tick(m)
    assert len(starts) == 4


def test_reserve_documented():
    text = (SCALER / "win-agent-scaler.env").read_text()
    assert re.search(r"^RESERVE_CPUS=2\s*$", text, re.M), "RESERVE_CPUS=2 not in win-agent-scaler.env"
