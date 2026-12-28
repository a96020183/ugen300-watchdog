"""Is the chip there, does the driver build and load, does the firmware start."""
from .base import DEVZONE, DRIVERS, Finding, change, forum, look, note, reinstall, rule
from .facts import ver


@rule
def driver_build(f):
    if 'wsl' in f.systems and f.has(r'(?:hailo|\bpcie?\b)[^.\n]{0,40}driver|driver[^.\n]{0,40}(?:hailo|\bpcie?\b)|/dev/hailo'):
        return Finding('wsl-driver', 82, 'The Hailo driver cannot be used in WSL2', 'WSL2 has its own kernel and does not pass PCIe devices on. HailoRT with the driver belongs on the computer that has the chip.',
                       [note('Use WSL2 only for the Dataflow Compiler and the Model Zoo. Install HailoRT for Windows, or Linux without WSL, to run a model on the chip.')], f.lines('wsl|driver'), forum(1697), 'limit')
    if not f.has(r'Failed to install PCIe driver to the DKMS tree|del_timer_sync|implicit declaration of function|DKMS(?!\.conf)[^\n]{0,60}(?:fail|error)|hailort-pcie-driver[^\n]{0,120}(?:exit status|post-installation)|kernel headers?[^\n]{0,60}(?:not found|cannot be found|missing)|(?:build|compil)\w*[^\n]{0,30}(?:pcie )?driver[^\n]{0,40}(?:fail|error)|pcie driver install\w*[^\n]{0,10}(?:fail|error)'):
        return None
    k, d = ver(f.kernel) if f.kernel else None, ver(f.driver) if f.driver else None
    ev = f.lines(r'DKMS|del_timer|implicit decl|exit status|headers|secure ?boot')
    if f.has(r'del_timer_sync') or (d == (5, 3, 0) and (not k or k >= (6, 15, 0))):
        return Finding('driver-kernel', 95 if k or f.has('del_timer_sync') else 84, 'Driver 5.3.0 does not build on kernel 6.15 or newer',
                       'Linux 6.15 removed del_timer_sync(), and the 5.3.0 driver uses it. 5.4.0 and the hotfix tag have the fix. The 4.x drivers do not use this function.',
                       [look('uname -r'), note(f'Build the tag v5.3.0-hotfix-kernel-above-6.15 of {DRIVERS}, or move driver, library and wheel together to 5.4.0 or newer.')],
                       ev, forum(19301, 19758) + [DRIVERS + '/pull/50'])
    if k and d and d < (4, 19, 0) and k >= (6, 6, 0):
        return Finding('driver-kernel', 90, f'Driver {f.driver} is too old for kernel {f.kernel}', 'Drivers before 4.19 do not build on kernels newer than 6.5.',
                       [note('Use driver, library and wheel 4.23 or newer, all the same version.')] + reinstall(f), ev, forum(3338, 4551, 5976))
    if f.has(r'headers?[^\n]{0,60}(?:not found|cannot be found|missing)'):
        return Finding('no-headers', 85, 'The kernel headers are missing, so the driver could not be built', 'The driver is compiled on your machine for the running kernel.',
                       [change('sudo apt install dkms build-essential linux-headers-$(uname -r)'), note('Raspberry Pi OS: the package is linux-headers-rpi-2712 (Pi 5) or linux-headers-rpi-v8.')] + reinstall(f)[-2:],
                       ev, forum(13763, 16825))
    return Finding('driver-build', 66, 'The PCIe driver could not be compiled for the running kernel',
                   'The package installs the source code and builds it on your machine. The real compiler error is in the log file, not on the screen.',
                   [look('cat /var/log/hailort-pcie-driver.deb.log; dkms status; uname -r'), change('sudo apt install dkms build-essential linux-headers-$(uname -r)'),
                    note('A function that no longer exists in the log means: the driver is older than the kernel. Use a newer driver, library and wheel together.')],
                   ev, forum(3338, 4551, 19301))


@rule
def secure_boot(f):
    key = f.has(r'Required key not available|Key was rejected by service')
    if not key and f.has(r'_pci: [^\n]*\(loaded\)$'):
        return None         # Secure Boot is on, and the driver is signed and running
    if key or (f.has(r'secure ?boot (?:is )?enabled|with secure ?boot|secure ?boot check|secure ?boot mode') and f.has(r'fail|error|not (?:load|install)|install[^\n]{0,30}driver')):
        return Finding('secure-boot', 90 if key else 64, 'Secure Boot refuses the Hailo driver because it is not signed' if key else 'Secure Boot may be in the way of the Hailo driver', 'The driver is built on your machine, so the firmware of the PC does not trust it.',
                       [look('mokutil --sb-state; cat /etc/os-release'), note('Is it the check of the Hailo package that fails? Then the operating system can be too new for it: HailoRT 4.23.0 does not support Ubuntu 25.04.'), note('Either sign the module with your own MOK key and enroll it, or turn Secure Boot off in the BIOS.')], f.lines(r'secure ?boot|key'), forum(17701))
    return None


@rule
def firmware_file_missing(f):
    if f.has(r'Failed to write file hailo/hailo8_fw\.bin|Firmware file not found|Mandatory fw file \S* not detected|Failed writing (?:\w+ ){0,2}firmware files?\. err -2\b|failed to (?:write|load)[^\n]{0,30}hailo8_fw(?:\.[\d.]+)?\.bin'):
        ten = f.family == '10' or f.has(r'SOC FIRST_STAGE|hailo1x')
        mod = 'hailo1x_pci' if ten else 'hailo_pci'
        return Finding('firmware-file-missing', 93, 'The driver could not read the firmware file at the moment it loaded',
                       'The chip has no firmware of its own: the driver sends it at every start. Either the file in /lib/firmware/hailo is missing or a dead link, '
                       'or the file is fine and the driver loaded too early in the boot, before the disk with the file was ready.',
                       [look('ls -lLR /lib/firmware/hailo/'),
                        look(f'modinfo -n {mod}; modinfo -F version {mod}   # a path below kernel/drivers is the older driver of the kernel package, not the one you installed'),
                        note('The older one is loaded? Its firmware file is not there after you installed another version. Move that file away, then run:'),
                        change('sudo depmod -a && sudo update-initramfs -u && sudo reboot   # only after you moved the older driver file away'),
                        change(f'sudo modprobe -r {mod} && sudo modprobe {mod}'), look('ls /dev/hailo* /dev/h1x*'),
                        note('A device file appears now? Then the firmware is fine and only the first load came too early. Shut down, take the power away for a few minutes and start again.'),
                        note('File missing? Install the driver package again: it brings the firmware files of its own version.' if ten else
                             'File missing? hailo8_fw.bin must be a real file, or a link to an existing hailo8_fw.<version>.bin of the driver version. Install the firmware package again.')] + reinstall(f),
                       f.lines(r'hailo8_fw\.bin|Firmware file not found|Mandatory fw|err -2'), forum(13051, 18116, 15783, 13261))
    return None


@rule
def firmware_boot(f):
    # The device tree for board 9 has layout_byte_swap 3 2 1 0 in 5.3.0 and 2 3 1 0 from 5.4.0 on; no other board changed. Read from Hailo's firmware packages.
    if f.has(r'SKU-ID(?: is)?:? ?9(?!\d)|u-boot-9\.dtb') and f.has(r'DDR failed|Timeout waiting for firmware file|on stage 2') and f.driver and ver(f.driver) < (5, 4, 0):
        return Finding('board-9-memory', 79, 'The memory settings for this board (SKU-ID 9) changed after your version', f'You have {f.driver}. In the firmware package 5.4.0 the order of the memory bytes is different for this board, and only for this one. Try the newer version before you send the module back.',
                       [note(f'Install driver, firmware and HailoRT 5.5.0 (at least 5.4.0), all the same version, from {DEVZONE}.'), change('sudo poweroff'), note('Take the power away, not only a restart. Then look at the start again:'), look('sudo dmesg | grep -i hailo'),
                        note('Same line with 5.4.0 or newer: test the module in another computer, then ask the shop or Hailo for a replacement.')], f.lines(r'SKU-ID|DDR failed|stage 2|firmware file'), forum(20048))
    if f.has(r'DDR failed|safety fatal interrupt'):
        return Finding('hardware', 88, 'The memory test on the Hailo-10H fails while it starts', 'This log line comes from the chip itself, so it is very likely the board or its power, not your software.',
                       [change('sudo poweroff'), note('Reseat the board and the ribbon cable and use the official power supply. Then test once with a fresh SD card and only the official package.'),
                        note('Same line again: ask the shop or Hailo for a replacement.')], f.lines(r'DDR|SAFETY'), forum(18790))
    if f.has(r'boot status (?:4294967295|0xffffffff)'):
        return Finding('pcie-link', 86, 'The chip dropped off the PCIe bus (every read returns 0xFFFFFFFF)',
                       'The driver works, but nothing answers. Usual reasons: the cable was moved while powered, it is not fully seated, or the chip needs a full power cycle.',
                       [change('sudo poweroff'), note('Unplug the power for 30 seconds. Reseat the ribbon cable at both ends and the M.2 module, then start again.'), look('lspci -nn | grep 1e60'),
                        note('Not solved: go back to PCIe gen 2 (remove dtparam=pciex1_gen=3), then try another cable or board.')], f.lines(r'boot status|soft reset|-110'), forum(18354))
    if f.has(r'--reset-type chip|already loaded, Firmware|batch was already loaded'):
        return None
    if f.has(r'Timeout waiting for (?:\w+ )?(?:\w+_STAGE )?(?:firmware|vDMA boot)|Failed writing (?:SOC|firmware)[^\n]*-110|Failed activating board -110|time(?:d )?out[^\n]{0,60}(?:firmware|fitImage|u-boot)|firmware load(?:ing)? fail'):
        return Finding('firmware-boot-timeout', 74, 'The chip is visible but does not finish loading its firmware',
                       'The driver sends the firmware over PCIe and the chip stops answering. Most often that is the PCIe link or the power supply, sometimes a defective module.',
                       [change('sudo poweroff'), note('Unplug the power for 30 seconds, reseat cable and module, use a strong power supply (27 W on a Pi 5).'), note('Try PCIe gen 1 or gen 2 instead of gen 3.'), look('sudo dmesg | grep -i hailo'),
                        note('Same result with a fresh system and unmodified packages: treat it as a hardware fault and ask for a replacement.')], f.lines(r'timeout|timed out|-110|firmware'), forum(18790, 19200, 19618))
    return None


@rule
def link_down_after_fw(f):
    down = f.has(r'pcie? ?link[^.\n]{0,20}(?:down|disconnect|drop|lost)|pciehp[^\n]*Link Down') and f.has(r'Firmware (?:Batch )?loaded|SOC Firmware|after (?:the )?firmware|hailo1x: Init')
    asleep = f.has(r'^(?![^\n]*(?:nvidia|nvme|amdgpu|xhci|iwlwifi))[^\n]*change power state from D3(?:hot|cold)')      # the kernel says so
    told = f.has(r'\bD3(?:hot|cold)?\b[^\n]{0,80}(?:never|(?:not|n.t) (?:come|wake|respond)|inaccessible|fail|\blost\b|dropp?ed)|no_power_mode[^.\n]{0,40}(?:fixed|solved|resolved|helped)')      # somebody says so
    if f.family != '10' or not (down or asleep or told):
        return None
    fatal = f.has(r'DPC: containment|severity=Uncorrected|severity=Uncorrectable|Surprise Down|\bSDES\b')
    if fatal or not (down or asleep) or f.has(r'Failed (?:to )?launch transfer'):       # lost by itself, or in the middle of the work: sleep is only the first suspect
        score, title = 72, 'The board loses the PCIe link; power saving is the first thing to rule out'
    else:
        score, title = 84, 'The board loses the PCIe link when the driver puts the Hailo-10H to sleep'
    return Finding('pcie-power-saving', score, title, 'The hailo1x driver switches the chip between the power states D0 and D3. Some host boards and PCIe switches do not bring the link back.',
                   [change('echo "options hailo1x_pci no_power_mode=Y" | sudo tee /etc/modprobe.d/hailo1x_pci.conf'), change('sudo reboot'), look('cat /sys/module/hailo1x_pci/parameters/no_power_mode'),
                    note('No change? Switch ASPM off (kernel parameter pcie_aspm.policy=performance; pcie_aspm=off only tells the kernel to leave the BIOS setting alone), then test without the adapter or switch and in another slot.')],
                   f.lines(r'\blink\b[^\n]*(?:down|lost|drop)|D3hot|D3cold|no_power_mode|DPC'), forum(18275, 20105))


@rule
def virtual_machine(f):
    if {'vm', 'proxmox'} & f.systems and f.has(r'vfio|pass ?through|passed? (?:it )?through|\bVM\b') and f.has(r'reset|crash|hard|reboot|fail|hang|\bFLR\b|\bFTR\b|not work') and not f.has('hailo1x'):
        old = f.driver and ver(f.driver) < (4, 21, 0)
        return Finding('vm-passthrough', 66, 'The chip does not survive being handed to a virtual machine (PCIe passthrough)',
                       'With passthrough the host resets the chip and the PCIe link drops for a moment. Old drivers, the hypervisor and some BIOS settings do not handle that.' + (f' Driver {f.driver} also fails in passthrough; 4.21 and 4.24 were reported as working.' if old else ''),
                       ([note('Move driver and library in the guest to 4.21 or newer, both the same version. One user tried every setting of the host first, and only this helped.')] if old else [look('modinfo -F version hailo_pci   # in the guest: older than 4.21 did not work in passthrough')]) +
                       [note('Works once and not after a restart of the guest? The function-level reset (FLR) can leave the chip in a half-started state. One user got it reliable by resetting the PCIe bridge above the chip on the host instead.'),
                        note('Does the whole host restart? Turn on hotplug for the PCIe slot in the BIOS: one server board treated the lost link as a fatal error.')] +
                       [note('On Proxmox, connect the device through a pcie-root-port with hotplug=off (the lines are in the thread), or use an LXC container with /dev/hailo0 instead of a VM.')],
                       f.lines(r'vfio|pass ?through|reset'), forum(14844, 19579, 17557))
    return None


@rule
def not_on_pcie(f):
    prose = f.has(r"(?:not|n't|never|nothing|no longer|cannot|nor)[^.\n]{0,50}\blspci\b|\blspci\b[^.\n]{0,60}(?:not (?:show|list|see|detect|recogni)|n't (?:show|list|see|detect)|nothing|empty|no (?:hailo|device))") or \
        f.has(r'pcie?[^\n]{0,40}link down') and not f.has(r'Probing on|Firmware (?:Batch )?loaded|SOC Firmware')       # after that the chip was there, and got lost
    if f.lspci_hailo or f.firmware or f.has(r'0b05:1d6f|VID_0B05&PID_1D6F') or not (f.lspci_hailo is False or prose):
        return None
    if f.family != '10' and f.has(r'usb[^\n]{0,30}(?:nvme|m\.?2)[^\n]{0,30}(?:adapter|enclosure)|(?:nvme|m\.?2)[^\n]{0,20}\busb'):
        return Finding('usb-nvme-adapter', 80, 'A USB-to-NVMe adapter cannot carry a Hailo M.2 module', 'These adapters turn USB into disk commands. The Hailo chip needs real PCIe, which only Thunderbolt or USB4 enclosures pass on.',
                       [note('Use an M.2 PCIe slot, a PCIe card, or a USB4/Thunderbolt enclosure on a host that has it.')], f.lines('usb'), forum(5913))
    if 'rpi' in f.systems:
        fix = [change('sudo poweroff'), note('Reseat the ribbon cable at both ends: straight, fully in, locked, right way round.'), note('Check that the power LED on the HAT comes on, and use the official 27 W supply.'),
               look('sudo rpi-eeprom-update   # is there a newer bootloader?'), change('sudo rpi-eeprom-update -a'), note('Boards that are not Raspberry Pi HATs may also need dtparam=pciex1 in /boot/firmware/config.txt.')]
    else:
        fix = [change('sudo poweroff'), note('Reseat the module. Check that the slot really has PCIe lanes: many M.2 slots are SATA only, and A+E slots may be Wi-Fi only.'),
               note('Try another slot or adapter, and turn PCIe power saving (ASPM) off in the BIOS.')]
    return Finding('not-on-pcie', 87 if f.lspci_hailo is False else 80, 'The computer does not see the chip at all, so this is not a driver problem',
                   'lspci lists devices even without a driver. No Hailo line means cable, slot, power or board.',
                   fix + [look('lspci -nn | grep 1e60'), note('Still nothing with another cable and another computer: the board is probably defective.')],
                   f.lines(r'lspci|link down'), forum(18570, 19960, 19571, 10248, 11814))


@rule
def adapter_card(f):
    if not f.status and not f.lspci_hailo and not f.has('^== system$') and f.has(r'bifurcat|pcie switch|adapter|expan(?:der|ds|sion)|pcie card|riser') and f.has(r'only (?:one|the|works?|sees?)|does ?n.t work|does not work|do not work|not (?:work|detect|being detected)|no power|what (?:pcie )?card|which (?:pcie )?(?:card|adapter)|compatib') \
            and f.has(r'(?:2|3|4|8|two|four|eight|several|multiple|bunch of)[^\n]{0,30}(?:hailo|module|ch\b|channel|slot|hat|m\.2)|B\+M|A\+E|m\.2'):
        return Finding('pcie-adapter', 64, 'The adapter or slot, not the Hailo module, decides what works here',
                       'Several modules in one slot need bifurcation support in the BIOS, or a card with its own PCIe switch chip. A single module needs a slot or adapter that passes on PCIe, not SATA.',
                       [look('lspci -tv'), note('Test each module alone in a slot that works. If the host cannot split its lanes, use a card with a PCIe switch chip. The AI HAT+ is not made to share the one lane of a Raspberry Pi 5: move the other device to USB.')], f.lines(r'adapter|expan|slot|power'), forum(19237, 19020, 19571))
    return None


@rule
def driver_not_loaded(f):
    if f.lspci_hailo is False or f.has(r'emulat(?:e|or|ion)') or not (64 in f.status or f.has(r"Can't find hailo(?:rt)? (?:pcie|driver) class|(?:hailo|pcie?)[^\n]{0,40}driver (?:is |was )?not (?:installed|found|loaded)|(?<!nvidia )(?<!cuda )(?<!gpu )\bdriver (?:is |was )?not (?:installed|loaded)|Failed listing hailo devices")):
        return None
    upd = f.has(r'(?:after|since|just)[^.\n]{0,60}(?:updat|upgrad|new kernel)|updated? (?:my|the|kernel|raspberry)|kernel (?:was )?(?:update|upgrade)')
    if f.lspci_hailo:
        why = 'lspci shows the chip, so the hardware is fine and only the driver is missing.'
    else:
        why = 'Two things give this message: the driver is not built for the running kernel, or the chip is not visible on PCIe (loose cable). The first command tells which one.'
    if upd:
        why = 'After a kernel update the driver has to be built again. ' + why
    return Finding('driver-not-loaded', 86 if f.lspci_hailo else 72, 'The Hailo driver is not running' + (' for the new kernel' if upd else ''), why,
                   [look('lspci -nn | grep 1e60')] + ([] if f.lspci_hailo else [note('No line? Then a new driver does not help: seat the module and its cable again, fasten the screw, and check the slot and the power.')])
                   + [look('uname -r; dkms status; lsmod | grep hailo; sudo dmesg | grep -i hailo')] + ([] if f.lspci_hailo else [note('A line with 1e60? Then only the driver is missing:')]) + reinstall(f),
                   f.lines(r"Can't find hailo|NOT_INSTALLED|not installed|not found"), forum(564, 7954, 11814, 18278))


@rule
def not_attached(f):
    if f.lspci_hailo and not f.status and not f.firmware and f.has(r'identify[^\n]*\n?[^\n]{0,60}(?:no(?:thing| output)|blank|empty)|(?:nothing|no output|blank|empty)[^\n]{0,60}identify|returns? nothing|not returning anything'):
        return Finding('not-attached', 64, 'The chip is on PCIe, but the driver did not start it', 'fw-control identify prints nothing when no driver has taken the chip. The kernel log names the reason: a missing firmware file, a second Hailo driver, or a driver that was not built for this kernel.',
                       [look('sudo dmesg | grep -i hailo'), look('lsmod | grep hailo; dkms status; ls -lL /lib/firmware/hailo/')] + reinstall(f), f.lines('identify|co-processor'), forum(18116, 13261, 18986))
    return None


@rule
def desc_page_size(f):
    if not f.has(r'desc[_ ]page[_ ]size[^\n]*(?:bigger|larger)'):
        return None
    m = f.has(r'(?:hw max desc page size|max on this host \()\s*(\d+)')
    size, conf = m.group(1) if m else '4096', 'hailo1x_pci' if f.family == '10' else 'hailo_pci'
    return Finding('desc-page-size', 97, f'This computer moves PCIe blocks of at most {size} bytes, and the driver assumes more', 'The kernel uses larger memory pages (16 KB on a Pi 5) than the PCIe controller can move in one piece.',
                   [change(f'echo "options {conf} force_desc_page_size={size}" | sudo tee /etc/modprobe.d/{conf}.conf'), change('sudo reboot')], f.lines(r'page[_ ]size'), forum(136, 3690))


@rule
def harmless_logs(f):
    if f.has(r'hailo8_(?:board|fw)_cfg\.bin') and not firmware_file_missing(f):
        alone = not f.status and not f.has(r'HailoRT\] \[error|Traceback')
        return Finding('harmless-log', 62 if alone else 20, 'The lines "Failed to write file hailo8_board_cfg.bin" and "hailo8_fw_cfg.bin" are normal', 'Both files are optional. Hailo confirms that the message is expected.',
                       [look('hailortcli fw-control identify   # an answer here means the installation works')], f.lines('_cfg.bin'), forum(13042), 'harmless')
    if f.has(r'AER:? Corrected|severity=Corrected'):
        return Finding('pcie-corrected', 72, 'Corrected PCIe errors: nothing is lost, but the link is weak', 'The hardware repeats the packet by itself while the errors say "Corrected".',
                       [note('If there are many: improve cooling, reseat the module, or limit the slot to PCIe gen 2.')], f.lines('AER|Corrected'), forum(5805), 'harmless')
    return None
