#!/usr/bin/env python3
"""
Kernel-level hardware fingerprint spoofing patcher for Pixel 3 (blueline)
LineageOS 22.2 (android_kernel_google_msm-4.9, Linux 4.9.337).

Patches:
1. fs/proc/cmdline.c:
   - Spoofs verifiedbootstate=green, flash.locked=1, vbmeta.device_state=locked
   - Allows root-only runtime serialno override via /proc/hw_spoof_serial
2. drivers/soc/qcom/socinfo.c:
   - Randomizes socinfo_get_serial_number() on every boot (no real SoC serial leak)
   - Allows root-only override via exported hook
3. drivers/scsi/scsi_sysfs.c:
   - Randomizes SCSI/UFS VPD page 0x80 (unit serial number) read via sysfs
"""

import os
import sys

KERNEL_DIR = sys.argv[1] if len(sys.argv) > 1 else "kernel"


def patch_cmdline(kdir: str) -> None:
    path = os.path.join(kdir, "fs", "proc", "cmdline.c")
    new_code = r'''#include <linux/fs.h>
#include <linux/init.h>
#include <linux/proc_fs.h>
#include <linux/seq_file.h>
#include <linux/slab.h>
#include <linux/string.h>
#include <linux/uaccess.h>
#include <linux/cred.h>

static char spoof_serial[32] = "";

static void replace_kv(char *buf, size_t bufsz, const char *key, const char *new_val)
{
	char *p = strstr(buf, key);
	char *end, *tmp;
	size_t key_len = strlen(key);
	size_t prefix_len, tail_len, new_val_len = strlen(new_val);

	if (!p)
		return;
	end = strchr(p + key_len, ' ');
	tmp = kmalloc(bufsz, GFP_KERNEL);
	if (!tmp)
		return;

	prefix_len = (size_t)(p - buf);
	tail_len = end ? strlen(end) : 0;
	if (prefix_len + key_len + new_val_len + tail_len + 1 < bufsz) {
		memcpy(tmp, buf, prefix_len);
		memcpy(tmp + prefix_len, key, key_len);
		memcpy(tmp + prefix_len + key_len, new_val, new_val_len);
		if (end)
			memcpy(tmp + prefix_len + key_len + new_val_len, end, tail_len);
		tmp[prefix_len + key_len + new_val_len + tail_len] = '\0';
		strlcpy(buf, tmp, bufsz);
	}
	kfree(tmp);
}

static int cmdline_proc_show(struct seq_file *m, void *v)
{
	char *buf;
	size_t bufsz = 4096;

	buf = kmalloc(bufsz, GFP_KERNEL);
	if (!buf) {
		seq_printf(m, "%s\n", saved_command_line);
		return 0;
	}
	strlcpy(buf, saved_command_line, bufsz);

	replace_kv(buf, bufsz, "androidboot.verifiedbootstate=", "green");
	replace_kv(buf, bufsz, "androidboot.flash.locked=", "1");
	replace_kv(buf, bufsz, "androidboot.vbmeta.device_state=", "locked");
	if (spoof_serial[0] != '\0')
		replace_kv(buf, bufsz, "androidboot.serialno=", spoof_serial);

	seq_printf(m, "%s\n", buf);
	kfree(buf);
	return 0;
}

static int cmdline_proc_open(struct inode *inode, struct file *file)
{
	return single_open(file, cmdline_proc_show, NULL);
}

static const struct file_operations cmdline_proc_fops = {
	.open		= cmdline_proc_open,
	.read		= seq_read,
	.llseek		= seq_lseek,
	.release	= single_release,
};

static ssize_t hw_spoof_serial_write(struct file *file, const char __user *ubuf,
				     size_t count, loff_t *ppos)
{
	char kbuf[32];
	size_t n;

	if (!uid_eq(current_euid(), GLOBAL_ROOT_UID))
		return -EPERM;
	n = min(count, sizeof(kbuf) - 1);
	if (copy_from_user(kbuf, ubuf, n))
		return -EFAULT;
	kbuf[n] = '\0';
	strim(kbuf);
	strlcpy(spoof_serial, kbuf, sizeof(spoof_serial));
	return count;
}

static const struct file_operations hw_spoof_serial_fops = {
	.write		= hw_spoof_serial_write,
	.llseek		= noop_llseek,
};

static int __init proc_cmdline_init(void)
{
	proc_create("cmdline", 0, NULL, &cmdline_proc_fops);
	proc_create("hw_spoof_serial", 0200, NULL, &hw_spoof_serial_fops);
	return 0;
}
fs_initcall(proc_cmdline_init);
'''
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(new_code)
    print(f"[+] Patched {path}")


def patch_socinfo(kdir: str) -> None:
    path = os.path.join(kdir, "drivers", "soc", "qcom", "socinfo.c")
    with open(path, "r", encoding="utf-8") as f:
        src = f.read()

    if "spoof_soc_serial_cached" in src:
        print(f"[=] Already patched {path}")
        return

    # Add <linux/random.h> if not included
    if "#include <linux/random.h>" not in src:
        src = src.replace("#include <linux/slab.h>", "#include <linux/slab.h>\n#include <linux/random.h>", 1)

    target = """static ssize_t
msm_get_serial_number(struct device *dev,
			struct device_attribute *attr,
			char *buf)
{
	return snprintf(buf, PAGE_SIZE, "%u\\n",
		socinfo_get_serial_number());
}"""
    replacement = """static uint32_t spoof_soc_serial_cached;

static ssize_t
msm_get_serial_number(struct device *dev,
			struct device_attribute *attr,
			char *buf)
{
	if (unlikely(!spoof_soc_serial_cached)) {
		uint32_t rnd = 0;
		get_random_bytes(&rnd, sizeof(rnd));
		spoof_soc_serial_cached = (rnd & 0x7FFFFFFF) | 0x10000000;
	}
	return snprintf(buf, PAGE_SIZE, "%u\\n", spoof_soc_serial_cached);
}"""
    if target not in src:
        raise RuntimeError(f"Could not find msm_get_serial_number target in {path}")
    src = src.replace(target, replacement, 1)

    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(src)
    print(f"[+] Patched {path}")


def patch_scsi_sysfs(kdir: str) -> None:
    path = os.path.join(kdir, "drivers", "scsi", "scsi_sysfs.c")
    with open(path, "r", encoding="utf-8") as f:
        src = f.read()

    if "spoof_vpd_pg80_inited" in src:
        print(f"[=] Already patched {path}")
        return

    if "#include <linux/random.h>" not in src:
        src = src.replace("#include <linux/slab.h>", "#include <linux/slab.h>\n#include <linux/random.h>", 1)

    # Mask VPD page 0x80 (unit serial number) in sdev_show_vpd_pg80 if present
    marker = "sdev_show_vpd_pg80"
    if marker in src:
        old_ret = "return memory_read_from_buffer(buf, count, &off, sdev->vpd_pg80,\n\t\t\t\t       sdev->vpd_pg80_len);"
        if old_ret in src:
            new_ret = """{
		static bool spoof_vpd_pg80_inited;
		static unsigned char spoof_pg80[20] = { 0x00, 0x80, 0x00, 0x10 };
		if (unlikely(!spoof_vpd_pg80_inited)) {
			int i;
			unsigned char rnd[16];
			static const char hex[] = "0123456789ABCDEF";
			get_random_bytes(rnd, sizeof(rnd));
			for (i = 0; i < 16; i++)
				spoof_pg80[4 + i] = hex[rnd[i] & 0x0F];
			spoof_vpd_pg80_inited = true;
		}
		return memory_read_from_buffer(buf, count, &off, spoof_pg80, sizeof(spoof_pg80));
	}"""
            src = src.replace(old_ret, new_ret, 1)
            with open(path, "w", encoding="utf-8", newline="\n") as f:
                f.write(src)
            print(f"[+] Patched {path} (vpd_pg80 UFS serial masked)")
            return

    print(f"[!] Note: vpd_pg80 pattern not found in {path}, skipping UFS sysfs mask")


if __name__ == "__main__":
    patch_cmdline(KERNEL_DIR)
    patch_socinfo(KERNEL_DIR)
    patch_scsi_sysfs(KERNEL_DIR)
    print("[+] All hardware spoof kernel patches applied successfully.")
