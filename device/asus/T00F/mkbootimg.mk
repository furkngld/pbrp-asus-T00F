# Copyright (C) 2016 The CyanogenMod Project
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

# This is a custom bootimage target file to be used on CM
# Set these variables on your BoardConfig.mk
#
# DEVICE_BASE_BOOT_IMAGE := path/to/stuff/existingboot.img
# DEVICE_BASE_RECOVERY_IMAGE := path/to/stuff/existingrecovery.img
# BOARD_CUSTOM_BOOTIMG_MK := path/to/intel-boot-tools/boot.mk
#

BASE_BOOT_IMAGE := $(DEVICE_BASE_BOOT_IMAGE)
BASE_RECOVERY_IMAGE := $(DEVICE_BASE_RECOVERY_IMAGE)

cmdline := $(PRODUCT_OUT)/cmdline
intel_mkbootimg := $(HOST_OUT_EXECUTABLES)/pack_intel

$(INSTALLED_RECOVERYIMAGE_TARGET): $(intel_mkbootimg) \
		$(recovery_kernel) \
		$(recovery_ramdisk)
	$(call pretty,"Target recovery image: $@")
	@echo "----- Making recovery osimage ------"${CL_RST}
	@echo "----- checking cmdline ------"${CL_RST}
	@echo $(BOARD_KERNEL_CMDLINE) > $(PRODUCT_OUT)/cmdline
	@echo "----- Recompressing recovery ramdisk with xz --check=crc32 -9e ------"
	@ls -lh $(recovery_kernel) $(recovery_ramdisk)
	@if gzip -t $(recovery_ramdisk) 2>/dev/null; then \
		echo "Detected gzip ramdisk -> converting to xz -9e"; \
		gzip -dc $(recovery_ramdisk) | xz --check=crc32 -9e -T0 > $(PRODUCT_OUT)/ramdisk-recovery-xz.img; \
	elif xz -t $(recovery_ramdisk) 2>/dev/null; then \
		echo "Detected xz ramdisk -> recompressing with xz -9e"; \
		xz -dc $(recovery_ramdisk) | xz --check=crc32 -9e -T0 > $(PRODUCT_OUT)/ramdisk-recovery-xz.img; \
	elif lz4 -t $(recovery_ramdisk) 2>/dev/null; then \
		echo "Detected lz4 ramdisk -> converting to xz -9e"; \
		lz4 -dc $(recovery_ramdisk) | xz --check=crc32 -9e -T0 > $(PRODUCT_OUT)/ramdisk-recovery-xz.img; \
	else \
		echo "Unknown ramdisk format, using as-is"; \
		cp $(recovery_ramdisk) $(PRODUCT_OUT)/ramdisk-recovery-xz.img; \
	fi
	@ls -lh $(PRODUCT_OUT)/ramdisk-recovery-xz.img
	$(intel_mkbootimg) $(BASE_RECOVERY_IMAGE) $(recovery_kernel) $(PRODUCT_OUT)/ramdisk-recovery-xz.img $(cmdline) $@
	@echo "Made recovery image: $@"${CL_RST}
	$(hide) $(call assert-max-image-size,$@,$(BOARD_RECOVERYIMAGE_PARTITION_SIZE))

$(INSTALLED_BOOTIMAGE_TARGET): $(intel_mkbootimg) \
		$(INSTALLED_KERNEL_TARGET) \
		$(INSTALLED_RAMDISK_TARGET)
	$(call pretty,"Target boot image: $@")
	@echo "----- checking cmdline ------"${CL_RST}
	@echo $(BOARD_KERNEL_CMDLINE) > $(PRODUCT_OUT)/cmdline
	@echo "----- Making boot osimage ------"${CL_RST}
	$(intel_mkbootimg) $(BASE_BOOT_IMAGE) $(INSTALLED_KERNEL_TARGET) $(INSTALLED_RAMDISK_TARGET) $(cmdline) $@
	@echo "Made boot image: $@"${CL_RST}
	$(hide) $(call assert-max-image-size,$@,$(BOARD_BOOTIMAGE_PARTITION_SIZE))
