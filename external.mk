define projection-source
	$(BR2_EXTERNAL_CARPLAY_PATH)/scripts/prepare-component \
		$(BR2_EXTERNAL_CARPLAY_PATH) $(1) $(if $(filter 1,$(PROJECTION_DEV)),worktree,pin) $(@D)/$(2)
endef

include $(sort $(wildcard $(BR2_EXTERNAL_CARPLAY_PATH)/package/*/*.mk))

ifeq ($(BR2_PACKAGE_RT_CARPLAY_DEMO)$(LUBAN_BOARD_D211_DEMO128_NAND),yy)
UBOOT_BOARD_DTS_EXTRA = $(BR2_EXTERNAL_CARPLAY_PATH)/board/d211/carplay.dtsi
BLUEZ_ALSA_CONF_OPTS += --with-dbusconfdir=/etc/dbus-1/system.d
endif
