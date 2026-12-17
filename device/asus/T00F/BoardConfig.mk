#
# Copyright 2026 The Android Open-Source Project
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#      http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.
#

DEVICE_PATH := device/asus/T00F

# Architecture (Intel Atom Z2560 CloverTrail+ / Saltwell, no SSE4.2)
TARGET_ARCH := x86
TARGET_ARCH_VARIANT := atom
TARGET_CPU_ABI := x86
TARGET_CPU_ABI_LIST := x86
TARGET_CPU_ABI_LIST_32_BIT := x86
TARGET_BOARD_PLATFORM := clovertrail
TARGET_BOOTLOADER_BOARD_NAME := clovertrail
TARGET_NEEDS_PLATFORM_TEXT_RELOCATIONS := true

# PBRP android-14.0 minimal manifest uses Scudo (external/jemalloc_new is omitted);
# SSE4.2 is stripped from external/scudo/Android.bp in build.yml for Atom Z2560 (max SSSE3).
MALLOC_SVELTE := false
MALLOC_SVELTE_FOR_LIBC32 := true

# Build system escape hatches for legacy Intel mkbootimg / host tools
BUILD_BROKEN_DUP_RULES := true
BUILD_BROKEN_USES_BUILD_HOST_EXECUTABLE := true
ALLOW_MISSING_DEPENDENCIES := true

# Kernel (prebuilt bzImage)
TARGET_PREBUILT_KERNEL := $(DEVICE_PATH)/prebuilt/kernel
BOARD_KERNEL_CMDLINE := init=/init pci=noearly loglevel=4 androidboot.bootmedia=sdcard androidboot.hardware=redhookbay watchdog.watchdog_thresh=60 androidboot.spid=xxxx:xxxx:xxxx:xxxx:xxxx:xxxx androidboot.serialno=01234567890123456789 ip=50.0.0.2:50.0.0.1::255.255.255.0::usb0:on vmalloc=172M panic=5

# Custom Intel OSIP boot/recovery packaging
BOARD_CUSTOM_BOOTIMG := true
BOARD_CUSTOM_MKBOOTIMG := $(DEVICE_PATH)/mkbootimg/mkbootimg-wrap
BOARD_CUSTOM_BOOTIMG_MK := $(DEVICE_PATH)/mkbootimg.mk
DEVICE_BASE_BOOT_IMAGE := $(DEVICE_PATH)/base_images/recovery.img
DEVICE_BASE_RECOVERY_IMAGE := $(DEVICE_PATH)/base_images/recovery.img
BOARD_RAMDISK_USE_XZ := true

# Partitions (OSIP recovery slot is strictly 32,000 * 512 bytes = 16,384,000)
BOARD_BOOTIMAGE_PARTITION_SIZE := 16777216
BOARD_RECOVERYIMAGE_PARTITION_SIZE := 16384000
BOARD_FLASH_BLOCK_SIZE := 131072
TARGET_USERIMAGES_USE_EXT4 := true
TARGET_USERIMAGES_USE_F2FS := true
BOARD_VENDORIMAGE_FILE_SYSTEM_TYPE := ext4
TARGET_COPY_OUT_VENDOR := vendor

# Recovery / TWRP / PBRP configuration
TARGET_NO_TWO_STEP_RECOVERY := true
TARGET_RECOVERY_PIXEL_FORMAT := "BGRA_8888"
# T00F psbfb has no fb_pan_display and FBIOPUT_VSCREENINFO triggers slow full DSI modeset;
# force single-buffer memcpy directly to fb0 for instant 60 FPS UI and no lost odd frames.
RECOVERY_GRAPHICS_FORCE_SINGLE_BUFFER := true
TW_FRAMERATE := 60
BOARD_GLOBAL_CFLAGS += -DNO_SECURE_DISCARD
TARGET_RECOVERY_FSTAB := $(DEVICE_PATH)/recovery.fstab
TW_THEME := portrait_hdpi
TW_BRIGHTNESS_PATH := "/sys/class/backlight/psb-bl/brightness"
TW_MAX_BRIGHTNESS := 255
TW_DEFAULT_BRIGHTNESS := 120
RECOVERY_SDCARD_ON_DATA := true
TW_INTERNAL_STORAGE_PATH := "/data/media/0"
TW_INTERNAL_STORAGE_MOUNT_POINT := "data"
TW_EXCLUDE_DEFAULT_USB_INIT := true
TW_NO_SCREEN_TIMEOUT := true

# Synaptics DSX (T00F) touchscreen stability & sensor blacklist (JSON-escaped \\n -> C \n)
TW_IGNORE_MAJOR_AXIS_0 := true
TW_INPUT_BLACKLIST := "hbtp_vm\\nkxtj9_accel\\nlightsensor-level\\nproximity\\ncompass\\nhall_input"
TW_DELAY_TOUCH_INIT_MS := 500

# Full PBRP feature set
TW_EXTRA_LANGUAGES := true
TW_INCLUDE_NTFS_3G := true
