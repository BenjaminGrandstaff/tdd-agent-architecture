# Count CPUs as well as memory before starting a Windows VM

The scaler starts a VM only if `MAX_VMS` and free memory allow it, but it never checks
CPUs. Each VM gets `VM_VCPUS` CPUs, so with several VMs running the host's CPUs are
overcommitted and every build slows down.

Before starting VMs, the scaler should also check CPUs. A VM may start only if, with it,
the scaler's VMs use no more CPUs than the host has (as `os.cpu_count()` reports) minus a
reserve kept for the host. Each of the scaler's VMs counts as `VM_VCPUS` CPUs.

The reserve is a new setting, `RESERVE_CPUS`, default 2, read from the environment like
the other settings. Document it in `win-agent-scaler.env` with the other size settings.

When CPUs are what stops a VM from starting, the log message should say so.
`MAX_VMS` and the memory check still apply as before.
