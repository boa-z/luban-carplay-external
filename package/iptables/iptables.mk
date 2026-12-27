# IPv4 gateway for the managed CarPlay access point.
IPTABLES_VERSION = 1.8.11
IPTABLES_SOURCE = iptables-$(IPTABLES_VERSION).tar.xz
IPTABLES_SITE = https://netfilter.org/projects/iptables/files
override IPTABLES_ENABLE_TARBALL = YES
IPTABLES_FORCE_BUILD_DIR = YES
IPTABLES_ENABLE_PATCH = NO
IPTABLES_SRCDIR = $(IPTABLES_DIR)
IPTABLES_LICENSE = GPL-2.0
IPTABLES_LICENSE_FILES = COPYING
IPTABLES_DEPENDENCIES = host-pkgconf
IPTABLES_CONF_OPTS = --disable-nftables --disable-ipv6 --disable-static --disable-bpf-compiler \
    --disable-nfsynproxy --libexecdir=/usr/lib --with-kernel=$(STAGING_DIR)/usr

$(eval $(autotools-package))

IPTABLES_TARBALL_SRC_PATH = $(IPTABLES_DL_DIR)/$(IPTABLES_SOURCE)
$(IPTABLES_TARGET_EXTRACT): $(IPTABLES_TARGET_SOURCE)
