import hashlib
import json
import os
from pathlib import Path
import re
import struct
import subprocess
import sys
import zlib
from configparser import ConfigParser


def require(condition, message):
    if not condition:
        raise SystemExit(f'CarPlay firmware: {message}')


def readelf(path, *options):
    return subprocess.check_output(['readelf', *options, path], text=True)


def verify_app(target, radio, carplay, androidauto):
    application = target / 'usr/bin/rt-carplay-demo'
    launcher = target / 'usr/bin/carplay-launcher'
    service = target / 'usr/bin/carplayd'
    controller = target / 'usr/bin/carplayctl'
    pending = [application]
    aa_apps = [target / 'usr/bin' / name for name in ('androidautod', 'androidauto-launcher', 'androidautoctl')]
    if androidauto:
        pending.extend(aa_apps)
    else:
        require(not any(binary.exists() for binary in aa_apps), 'unexpected Android Auto executables')
    if carplay:
        pending.extend([launcher, service, controller])
    else:
        require(not any(path.exists() for path in (launcher, service, controller)), 'unexpected CarPlay executables')
    require(os.access(target / 'usr/libexec/projection-switch', os.X_OK) == (carplay and androidauto),
            'protocol selector differs from firmware configuration')
    require((target / 'usr/libexec/projection-process').is_file(), 'missing supervisor functions')
    require(os.access(target / 'usr/libexec/projection-service', os.X_OK), 'missing service controller')
    for binary in pending:
        require(os.access(binary, os.X_OK), f'{binary.name} missing or nonexecutable')
        header = readelf(binary, '-h')
        require('ELF64' in header and 'RISC-V' in header and 'double-float ABI' in header,
                f'{binary.name} must use the RISC-V 64-bit double-float ABI')
        interpreter = re.search(r'Requesting program interpreter: /([^\]]+)', readelf(binary, '-l'))
        require(interpreter and (target / interpreter.group(1)).is_file(), f'{binary.name} target ELF interpreter missing')
    if androidauto:
        aa_dynamic = readelf(aa_apps[1], '-d')
        require(re.search(r'\(RPATH\).*?\[\$ORIGIN/\.\./local/lib\]', aa_dynamic), 'Android Auto launcher MPP path missing')
        require(all(name not in aa_dynamic for name in ('libusb', 'libgio', 'libasound', 'librtaa', 'libmbed')),
                'Android Auto launcher must be independent of transport, audio and protocol libraries')
        require('libmpp' not in readelf(aa_apps[0], '-d'), 'androidautod must run without MPP')
        require(re.search(r'\(RPATH\).*?\[\$ORIGIN/\.\./local/lib\]', readelf(application, '-d')),
                'Android Auto display requires the inherited MPP runtime search path')
        require((target / 'etc/dbus-1/system.d/bluealsa.conf').is_file(), 'BlueALSA D-Bus policy missing')
    directories = [target / name for name in ('lib', 'usr/lib', 'usr/local/lib')]
    runtime = (
        'usr/sbin/ip', 'usr/sbin/iw', 'usr/sbin/hostapd', 'usr/bin/hostapd_cli',
        'usr/sbin/udhcpd', 'usr/libexec/bluetooth/bluetoothd', 'usr/bin/btattach',
        'usr/bin/bluetoothctl', 'usr/bin/btmon', 'usr/bin/hciconfig',
    )
    require(not (target / 'etc/init.d/S90adbd').exists(), 'USB developer service must be started explicitly')
    require(os.access(target / 'usr/bin/projection-usb-files', os.X_OK), 'missing USB file exchange command')
    runtime += ('usr/bin/adbd', 'usr/libexec/projection-file-worker')
    if carplay:
        runtime += ('usr/sbin/iptables', 'usr/sbin/wpa_supplicant')
        for extension in ('conntrack', 'MASQUERADE'):
            require((target / f'usr/lib/xtables/libxt_{extension}.so').is_file(), f'missing iptables {extension} extension')
    if androidauto:
        runtime += ('usr/bin/bluealsa',)
    if radio == 'rtl8733bs':
        runtime += ('usr/bin/carplay-rtk-hciattach',)
        for filename in ('rtl8733bs_fw', 'rtl8733bs_config'):
            require((target / 'lib/firmware/rtlbt' / filename).is_file(), f'{filename} missing from rootfs')
    else:
        require(not (target / 'usr/bin/carplay-rtk-hciattach').exists(), 'unexpected Realtek attach utility in AIC build')
    require(not (target / 'usr/bin/rtk_hciattach').exists(), 'vendor overlay contains a prebuilt Realtek attach utility')
    if carplay:
        launcher_dynamic = readelf(launcher, '-d')
        require(re.search(r'\(RPATH\).*?\[\$ORIGIN/\.\./local/lib\]', launcher_dynamic),
                'the launcher requires the inherited MPP runtime search path')
        require(all(library not in launcher_dynamic for library in ('libusb', 'libgio', 'libasound')),
                'the launcher must run without USB, BlueZ and ALSA libraries')
        require('libmpp' not in readelf(service, '-d'), 'the CarPlay service must run without MPP')
    for name in runtime:
        binary = target / name
        require(os.access(binary, os.X_OK), f'{name} missing or nonexecutable')
        pending.append(binary)
    bluetooth = ConfigParser()
    bluetooth.read(target / 'etc/bluetooth/main.conf')
    require(bluetooth.get('General', 'ControllerMode', fallback='') == 'dual' and
            bluetooth.get('General', 'Class', fallback='') == '0x000408',
            'BlueZ must enable Classic inquiry with the hands-free device class')
    bonds = target / 'var/lib/bluetooth'
    require(bonds.is_dir() and not bonds.is_symlink() and (bonds.stat().st_mode & 0o777) == 0o700,
            'BlueZ bond storage must be a private directory in the root filesystem')
    bluetoothd = (target / 'usr/libexec/bluetooth/bluetoothd').read_bytes()
    for uuid in (b'00000000-deca-fade-deca-deafdecacafe', b'02030302-1d19-415f-86f2-22a2106a0a77',
                 b'2d8d2466-e14d-451c-88bc-7301abea291a', b'ec884348-cd41-40a2-9727-575d50bf1fd3'):
        if carplay:
            require(uuid + b'\0' in bluetoothd, f'Classic inquiry UUID {uuid.decode()} missing from BlueZ')
    inspected = set()
    while pending:
        binary = pending.pop().resolve()
        if binary in inspected:
            continue
        inspected.add(binary)
        for library in re.findall(r'\(NEEDED\).*?\[([^\]]+)\]', readelf(binary, '-d')):
            candidate = next((directory / library for directory in directories if (directory / library).is_file()), None)
            require(candidate, f'{binary.name} needs {library}, missing from rootfs')
            pending.append(candidate)
    for service in ('etc/init.d/S95androidauto', 'usr/libexec/androidauto-supervisor'):
        require(os.access(target / service, os.X_OK) == androidauto, f'{service} differs from protocol configuration')
    boot = target / 'etc/androidauto/boot-mode'
    expected = os.environ.get('ANDROID_AUTO_BOOT') or ('off' if carplay else 'auto')
    if not androidauto or expected == 'off':
        require(not os.path.lexists(boot), 'unexpected Android Auto boot settings')
    else:
        require(expected in ('auto', 'wireless-first', 'wireless', 'usb') and boot.is_file() and
                boot.read_bytes() == f'{expected} standard auto auto auto\n'.encode(),
                'invalid Android Auto boot settings')
    for service in ('etc/init.d/S20carplay', 'usr/libexec/carplay-supervisor', 'usr/libexec/carplay-ap'):
        require(os.access(target / service, os.X_OK) == carplay, f'{service} differs from protocol configuration')
    for service in ('etc/init.d/S00-carplay-boot', 'etc/init.d/S10mdev',
                    'etc/init.d/S39carplay-bt', 'etc/init.d/S41carplay-ethernet',
                    'usr/libexec/carplay-boot-mark', 'usr/bin/carplay-boot-report',
                    'sbin/udhcpc'):
        require(os.access(target / service, os.X_OK), f'{service} missing or nonexecutable')
    for script in ('S50telnet', 'S98carplay', 'S99burn-in'):
        require(not (target / 'etc/init.d' / script).exists(), f'vendor {script} startup present')
    if carplay:
        require(b'wait_enabled\0' in (target / 'usr/bin/hostapd_cli').read_bytes(),
                'hostapd control client must support event-driven AP readiness')
    inittab = (target / 'etc/inittab').read_text().splitlines()
    remount = '::sysinit:/bin/mount -o remount,rw /'
    startup = '::sysinit:/etc/init.d/rcS'
    require(remount in inittab and startup in inittab and inittab.index(remount) < inittab.index(startup),
            'BusyBox init must remount the root filesystem read-write before services start')
    return hashlib.sha256(application.read_bytes()).hexdigest()


def field(data):
    return data.rstrip(b'\0').decode('ascii')


def verify_image(path, record):
    data = path.read_bytes()
    require(len(data) == record['size'] and hashlib.sha256(data).hexdigest() == record['sha256'],
            f'{path.name} size or SHA-256 mismatch')
    header = struct.unpack_from('<8s64s64s64s64s4s64s7I', data)
    magic, platform, product, _, media, _, geometry = map(field, header[:7])
    require((magic, platform, product, media, geometry) ==
            ('AIC.FW', 'd211', 'demo128_nand_page_2k_block_128k', 'spi-nand', 'P=2K,B=128K'),
            'unexpected board or NAND geometry')
    meta, meta_size, payload, payload_size, extensions, _, extension_size = header[7:]
    require(meta == 2048 and meta_size % 512 == 0 and meta + meta_size == payload and
            payload + payload_size == len(data) and not extensions and not extension_size, 'invalid image bounds')
    partitions = {
        'spl': ('spl', 1024 * 1024), 'uboot': ('uboot', 1024 * 1024),
        'env': ('env;env_r', 256 * 1024), 'logo': ('logo', 768 * 1024),
        'kernel': ('kernel', 12 * 1024 * 1024), 'recovery': ('recovery', 16 * 1024 * 1024),
        'rootfs': ('ubiroot:rootfs', 64 * 1024 * 1024),
    }
    expected = {'image.info', *(f'image.updater.{name}' for name in ('ddr', 'env', 'uboot', 'logo', 'spl')),
                *(f'image.target.{name}' for name in partitions)}
    seen = set()
    end = payload
    for entry in range(meta, payload, 512):
        magic, name, part, offset, size, crc, _, _, filename = struct.unpack_from('<8s64s64s4I64s64s', data, entry)
        name = field(name)
        require(field(magic) == 'META' and name in expected - seen, f'invalid metadata entry {name}')
        seen.add(name)
        if name == 'image.info':
            require(offset == 0 and size == meta, 'invalid image.info extent')
        else:
            require(offset == end and size > 0 and offset + size <= len(data), f'invalid {name} extent')
            end = offset + ((size + 2047) // 2048) * 2048
            basename = field(filename)
            require(Path(basename).name == basename, f'invalid component filename {basename}')
            require(data[offset:offset + size] == (path.parent / basename).read_bytes(),
                    f'{name} differs from staged component {basename}')
        require(zlib.crc32(data[offset:offset + size]) == crc, f'{name} CRC mismatch')
        if name.startswith('image.target.'):
            partition, limit = partitions[name.rsplit('.', 1)[-1]]
            require(field(part) == partition and size <= limit, f'{name} exceeds or differs from its partition')
    require(seen == expected and end == len(data), 'incomplete D211 firmware image')
    print(f'{path.name}: {len(data)} bytes, {len(seen)} component CRCs and partition bounds verified')


output = Path(sys.argv[1])
images = output / 'images'
manifest = json.loads((images / 'firmware-manifest.json').read_text())
config = (output / '.config').read_text().splitlines()
protocols = [name for name in ('carplay', 'androidauto') if f'BR2_PACKAGE_RT_{name.upper()}=y' in config]
require(protocols and manifest['protocols'] == protocols, 'protocol selection mismatch')
androidauto = 'androidauto' in protocols
carplay = 'carplay' in protocols
for name in ('rt-carplay', 'rt-androidauto', 'rt-carplay-demo'):
    if name != 'rt-carplay-demo' and name[3:] not in protocols:
        require(name not in manifest['components'], f'unexpected {name} SDK')
        continue
    source_pin = (output / f'build/{name}-custom/source/.source-revision').read_text().strip()
    pattern = r'[0-9a-f]{40}(-dirty)?' if manifest['source_mode'] == 'worktree' else r'[0-9a-f]{40}'
    require(re.fullmatch(pattern, source_pin) and manifest['components'][name] == source_pin,
            f'inconsistent revision for {name}')
binary = (output / 'target/usr/bin/rt-carplay-demo').read_bytes()
require((b'androidauto-tcp\x00' in binary) == androidauto,
        'Android Auto TCP entry point differs from product configuration')
require((b'androidauto-usb\x00' in binary) == androidauto,
        'Android Auto USB entry point differs from product configuration')
require((b'androidauto-wireless\x00' in binary) == androidauto,
        'Android Auto wireless entry point differs from product configuration')
if androidauto:
    require(b'--display\x00' in binary, 'Android Auto board display mode missing from receiver')
    require(b'--pair-display\x00' in binary, 'Android Auto touchscreen pairing missing from receiver')
radio = (output / 'target/usr/share/carplay/radio').read_text().strip()
require(radio in ('aic8800d40', 'rtl8733bs') and radio == manifest.get('wireless_module'),
        'wireless module differs from the firmware manifest')
require(f'BR2_CARPLAY_RADIO_{radio.upper()}=y' in (output / '.config').read_text().splitlines(),
        'packaged wireless module differs from the Buildroot configuration')
require(verify_app(output / 'target', radio, carplay, androidauto) == manifest['application_sha256'], 'application hash mismatch')
programs = {'carplayd', 'carplay-launcher', 'carplayctl'} if carplay else set()
require(set(manifest['carplay_programs_sha256']) == programs,
        'CarPlay service and launcher checksums missing or unexpected')
for name in programs:
    program = output / 'target/usr/bin' / name
    require(hashlib.sha256(program.read_bytes()).hexdigest() == manifest['carplay_programs_sha256'][name],
            f'{name} checksum mismatch')
profile = (output / 'target/usr/share/carplay/auth-profile').read_text().strip()
require(profile in (('hardware', 'software') if carplay else ('none',)) and manifest.get('authentication_profile') == profile,
        'authentication profile differs from the firmware manifest')
require(profile == os.environ.get('CARPLAY_AUTH_PROFILE', profile),
        'packaged authentication profile differs from the requested profile')
caches = output / 'build/rt-carplay-demo-custom/build/CMakeCache.txt'
cache = caches.read_text().splitlines()
if carplay:
    cache += (output / 'build/rt-carplay-custom/build/CMakeCache.txt').read_text().splitlines()
profile_file = output / 'target/usr/share/carplay/diplay-local.args'
exported_profile = images / profile_file.name
embedded_identity = bool(os.environ.get('CARPLAY_PRIVATE_MFI_DIR'))
require(manifest.get('authentication_identity_embedded', False) == embedded_identity and
        (not embedded_identity or (profile == 'software' and (output / '.carplay-private').is_file())),
        'invalid embedded authentication identity configuration')
if profile == 'software':
    require('CARPLAY_MFI_HARDWARE:BOOL=OFF' in cache and 'RTCP_MFI_SOFTWARE:BOOL=ON' in cache,
            'software profile requires software authentication without an I2C provider')
    credentials = output / 'target/var/lib/carplay-mfi'
    require(credentials.is_dir() and not credentials.is_symlink() and
            (credentials.stat().st_mode & 0o777) == 0o700,
            'MFi provisioning directory must be private')
    if embedded_identity:
        require({file.name for file in credentials.iterdir()} == {'certificate.p7b', 'identity.pk8'},
                'private firmware must contain exactly the configured MFi identity pair')
        for file in credentials.iterdir():
            require(file.is_file() and not file.is_symlink() and (file.stat().st_mode & 0o777) == 0o600 and
                    file.read_bytes() == (Path(os.environ['CARPLAY_PRIVATE_MFI_DIR']) / file.name).read_bytes(),
                    'staged MFi identity differs from the configured private input')
    else:
        require(not any(credentials.iterdir()), 'regular firmware must have an empty MFi provisioning directory')
    profile_bytes = profile_file.read_bytes()
    lines = profile_bytes.decode().splitlines()
    require(lines and re.fullmatch(r'# Source: https://github\.com/shihabal3amri/DiPlay/blob/[a-f0-9]{40}/'
                         r'shared/src/main/java/com/shilapi/xcertplay/mfi/LocalMfiAuthenticationClient\.kt', lines[0]),
            'DiPlay configuration must point to a pinned upstream source')
    require(lines[1:] == ['--mfi-mode', 'software', '--mfi-protocol', '3',
                          '--mfi-cert', '/var/lib/carplay-mfi/certificate.p7b',
                          '--mfi-key', '/var/lib/carplay-mfi/identity.pk8'] and profile_bytes.endswith(b'\n'),
            'unexpected default DiPlay LOCAL arguments')
    digest = hashlib.sha256(profile_bytes).hexdigest()
    require(exported_profile.read_bytes() == profile_bytes and manifest.get('authentication_configuration') == {
        'file': profile_file.name, 'source': lines[0].removeprefix('# Source: '), 'sha256': digest,
    } and f'{digest}  {profile_file.name}' in (images / 'SHA256SUMS').read_text().splitlines(),
            'DiPlay configuration differs between target, artifact, manifest or checksums')
elif profile == 'hardware':
    require('CARPLAY_MFI_HARDWARE:BOOL=ON' in cache and 'RTCP_MFI_SOFTWARE:BOOL=OFF' in cache,
            'hardware profile must use the I2C provider with software signing disabled')
if profile != 'software':
    require(not profile_file.exists() and not exported_profile.exists() and 'authentication_configuration' not in manifest,
            'hardware profile contains an unexpected DiPlay configuration')
kernel_config = (output / 'build/linux-5.10/.config').read_text().splitlines()
require(('CONFIG_USB_APPLE_CARPLAY=y' in kernel_config) == carplay, 'Apple USB mode differs from product configuration')
for option in ('USB_NET_CDC_NCM', 'USB_IPHETH', 'IP_NF_FILTER', 'IP_NF_NAT',
               'NETFILTER_XT_MATCH_CONNTRACK', 'IP_NF_TARGET_MASQUERADE') if carplay else ():
    require(f'CONFIG_{option}=y' in kernel_config, f'kernel CONFIG_{option} must be built in')
for option in ('IPV6', 'KEYBOARD_ADC', 'ARTINCHIP_GPAI', 'USB_CONFIGFS_F_FS', 'NET_NS', 'I2C_CHARDEV', 'NET_ARTINCHIP_MAC',
               'BT_HCIUART', 'BT_HCIUART_H4', 'RFKILL_GPIO', 'DEVTMPFS_MOUNT', 'BACKLIGHT_PWM', 'REALTEK_PHY'):
    require(f'CONFIG_{option}=y' in kernel_config, f'kernel CONFIG_{option} must be built in')
if radio == 'rtl8733bs':
    require('CONFIG_RTL8733BS=m' in kernel_config and 'CONFIG_BT_HCIUART_3WIRE=y' in kernel_config and
            '# CONFIG_AIC8800_SDIO_WLAN_SUPPORT is not set' in kernel_config and
            any((output / 'target/lib/modules').rglob('8733bs.ko*')),
            'RTL8733BS requires the Realtek SDIO module and kernel H5 transport')
else:
    require('CONFIG_AIC8800_SDIO_WLAN_SUPPORT=m' in kernel_config and
            '# CONFIG_RTL8733BS is not set' in kernel_config,
            'AIC8800D40 requires the AIC SDIO driver')
dtb = subprocess.check_output([output / 'host/bin/dtc', '-q', '-I', 'dtb', '-O', 'dts', images / 'u-boot.dtb'], text=True)
ethernet = re.search(r'ethernet@10280000\s*\{([^{}]+?)\n\s*mdio\s*\{([^{}]+)', dtb)
require(ethernet and 'status = "okay";' in ethernet.group(1) and
        'phy-mode = "rmii";' in ethernet.group(1) and 'assigned-clocks = ' in ethernet.group(1) and
        'aic,reset-before-mdio;' in ethernet.group(1) and 'aic,use_extclk;' in ethernet.group(1) and
        'max-speed = <0x64>;' in ethernet.group(1) and 'phy-addr = <0x01>;' in ethernet.group(1) and
        'assigned-clock-rates = <0x17d7840>;' in ethernet.group(1) and
        'phy-reset-gpios' not in ethernet.group(1),
        'GMAC0 RMII and 25 MHz PHY reference must be configured in the packaged device tree')
mdio = ethernet.group(2)
phy_reset = re.search(r'reset-gpios = <(0x[0-9a-f]+) 0x06 0x01>;', mdio)
pins = re.search(r'gmac0-2\s*\{[^{}]*\{\s*pinmux = <([^>]+)>;', dtb)
require(phy_reset and 'reset-delay-us = <0xc350>;' in mdio and
        'reset-post-delay-us = <0xc350>;' in mdio and
        re.search(r'artinchip,bank-name = "PE";[^{}]*phandle = <' + phy_reset.group(1) + '>;', dtb) and
        pins and '0x40606' not in pins.group(1).split(),
        'GMAC0 must reset its PHY with active-low PE6 before the MDIO scan')
panel = re.search(r'panel_lvds\s*\{([^{}]+)', dtb)
backlight = re.search(r'backlight\s*\{([^{}]+)', dtb)
require(panel and 'backlight = ' in panel.group(1) and 'enable-gpios' not in panel.group(1) and
        backlight and 'status = "okay";' in backlight.group(1),
        'LVDS panel must use the PWM backlight on D213 PC7')
i2c = re.search(r'i2c@19220000\s*\{([^{}]+)', dtb)
require(i2c and 'status = "okay";' in i2c.group(1), 'MFi I2C0 disabled in packaged device tree')
usb_host = re.search(r'usb@10220000\s*\{([^{}]+)', dtb)
usb_pins = re.search(r'usb1-0\s*\{\s*phandle = (\S+);', dtb)
require(usb_host and usb_pins and 'status = "okay";' in usb_host.group(1) and
        'pinctrl-names = "default";' in usb_host.group(1) and
        f'pinctrl-0 = {usb_pins.group(1)};' in usb_host.group(1),
        'USB1 host must select the USB1 data pin group in the packaged device tree')
uart = re.search(r'serial@18717000\s*\{([^{}]+)', dtb)
require(uart and 'status = "okay";' in uart.group(1) and
        'serial7 = "/soc/serial@18717000";' in dtb, f'{radio} requires UART7 as /dev/ttyS7')
fit = (images / 'kernel.itb').read_bytes()
require(fit.startswith(b'\xd0\x0d\xfe\xed'), 'invalid kernel FIT header')
for component in ('Image', 'fw_dynamic.bin', 'u-boot.dtb'):
    require((images / component).read_bytes() in fit, f'{component} missing from kernel FIT')
require(len(manifest['images']) == 1, 'expected one deployable D211 NAND image')
for filename, record in manifest['images'].items():
    verify_image(images / filename, record)
