include $(sort $(wildcard $(BR2_EXTERNAL_CARPLAY_PATH)/package/*/*.mk))

ifeq ($(BR2_PACKAGE_RT_CARPLAY_DEMO)$(LUBAN_BOARD_D211_DEMO128_NAND),yy)
UBOOT_BOARD_DTS_EXTRA = $(BR2_EXTERNAL_CARPLAY_PATH)/board/d211/carplay.dtsi
endif
