# Builds every Bug Zoo scenario twice: <name>_bug and <name>_fixed.
# Run after sourcing the QNX environment (qnxsdp-env.sh / qnxsdp-env.bat).
#   make            -> x86_64 (QEMU / VirtualBox / VMware targets)
#   make ARCH=aarch64le  -> Raspberry Pi and other ARM64 targets

ARCH ?= x86_64
CC = qcc
CFLAGS = -Vgcc_nto$(ARCH) -O2 -Wall -Wextra -std=gnu11
OUT = build/$(ARCH)

SCENARIOS = priority_inversion deadline_miss ipc_chain
BINS = $(foreach s,$(SCENARIOS),$(OUT)/$(s)_bug $(OUT)/$(s)_fixed)

all: $(BINS)

# GNU make replaces only the first % in a prerequisite; expand the stem ($*) twice instead.
.SECONDEXPANSION:

$(OUT):
	mkdir -p $(OUT)

$(OUT)/%_bug: $$*/$$*.c common/ktd_common.h | $(OUT)
	$(CC) $(CFLAGS) -o $@ $<

$(OUT)/%_fixed: $$*/$$*.c common/ktd_common.h | $(OUT)
	$(CC) $(CFLAGS) -DKTD_FIXED -o $@ $<

clean:
	rm -rf build

.PHONY: all clean
