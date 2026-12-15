LOCAL_PATH := $(call my-dir)

ifeq ($(TARGET_DEVICE),T00F)
include $(call all-subdir-makefiles,$(LOCAL_PATH))
endif
