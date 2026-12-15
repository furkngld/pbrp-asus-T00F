# Inherit from common AOSP recovery base
$(call inherit-product, $(SRC_TARGET_DIR)/product/base.mk)

# Inherit some common PBRP stuff
$(call inherit-product, vendor/pb/config/common.mk)

# Device identifiers
PRODUCT_DEVICE := T00F
PRODUCT_NAME := pb_T00F
PRODUCT_BRAND := asus
PRODUCT_MODEL := ASUS_T00F
PRODUCT_MANUFACTURER := asus

# Assert
TARGET_OTA_ASSERT_DEVICE := T00F,T00F1,T00G,T00J,T00J1,ASUS_T00J,ASUS_T00G,ASUS_T00F,a600cg,a500cg,a501cg

# Recovery init & fstab
PRODUCT_COPY_FILES += \
    $(LOCAL_PATH)/recovery/root/init.recovery.redhookbay.rc:$(TARGET_COPY_OUT_RECOVERY)/root/init.recovery.redhookbay.rc \
    $(LOCAL_PATH)/recovery.fstab:$(TARGET_COPY_OUT_RECOVERY)/root/system/etc/recovery.fstab
