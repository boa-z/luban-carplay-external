/* SPDX-License-Identifier: GPL-3.0-or-later */
#define _GNU_SOURCE
#include <grp.h>
#include <sched.h>
#include <stdio.h>
#include <sys/prctl.h>
#include <unistd.h>

/* The SDK's adbd runs without the host shell, network or receiver state. */
int main(void)
{
    if (unshare(CLONE_NEWNET) || chroot("/run/projection-files") || chdir("/") ||
        setgroups(0, NULL) || setgid(2000) || setuid(2000) || prctl(PR_SET_NO_NEW_PRIVS, 1, 0, 0, 0))
    {
        perror("projection-file-worker");
        return 1;
    }
    execle("/adbd", "adbd", (char *)NULL, (char *[]){ "LD_LIBRARY_PATH=/lib", NULL });
    perror("adbd");
    return 1;
}
