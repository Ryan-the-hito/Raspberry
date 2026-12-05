/* Raspberry's icon in the Dock (packaged build, 2026-11-29 — Ryan's way).
 *
 * Raspberry.app (bundle id com.ryanthehito.raspberry) is only this small program. The real Raspberry is
 * Contents/Helpers/Raspberry Agent.app: it has no Dock icon, so when it comes to the front by itself the person
 * stays where they are — over another app's full-screen Space too. (macOS 27: a click on the Dock icon of a
 * RUNNING app always takes the person back to the ordinary desktop, whatever its windows are; tried on the
 * real screen.) A click on this icon therefore never finds it running: it wakes the agent and quits.
 *
 *   agent running   one line "show" on its local socket (app_desktop.SingleInstance): open / close the launcher
 *   not running     the agent is started in the background with --open: it opens the launcher once ready
 *
 * The socket's name = /tmp/ryanthehito-raspberry-<first 8 hex of md5(data folder)>-<uid>.sock, the data folder =
 * $HOME/Library/Application Support/com.ryanthehito.raspberry (the same as the agent computes).
 * Build: clang -O2 -mmacosx-version-min=15.0 -arch arm64 -arch x86_64 -o raspberry-dock raspberry-dock.c
 */
#include <CommonCrypto/CommonDigest.h>
#include <limits.h>
#include <mach-o/dyld.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/socket.h>
#include <sys/un.h>
#include <unistd.h>
#include <libgen.h>

/* send_show = 0: only ask whether the agent runs (its socket answers), without opening / closing anything */
static int wake_running_agent(int send_show) {
    const char *home = getenv("HOME");
    if (home == NULL || home[0] == '\0') return 0;
    char data[PATH_MAX];
    snprintf(data, sizeof data, "%s/Library/Application Support/com.ryanthehito.raspberry", home);
    unsigned char md[CC_MD5_DIGEST_LENGTH];
#pragma clang diagnostic push
#pragma clang diagnostic ignored "-Wdeprecated-declarations"
    CC_MD5(data, (CC_LONG)strlen(data), md);           /* only a name, as the agent's Python hashlib.md5 */
#pragma clang diagnostic pop
    struct sockaddr_un address;
    memset(&address, 0, sizeof address);
    address.sun_family = AF_UNIX;
    snprintf(address.sun_path, sizeof address.sun_path, "/tmp/ryanthehito-raspberry-%02x%02x%02x%02x-%d.sock",
             md[0], md[1], md[2], md[3], (int)getuid());
    int fd = socket(AF_UNIX, SOCK_STREAM, 0);
    if (fd < 0) return 0;
    if (connect(fd, (struct sockaddr *)&address, sizeof address) != 0) { close(fd); return 0; }
    if (!send_show) { close(fd); return 1; }
    ssize_t sent = write(fd, "show\n", 5);
    usleep(80 * 1000);                                   /* let the agent read it before the socket closes */
    close(fd);
    return sent == 5;
}

int main(int argc, char **argv) {
    /* "autostart": a login item that still names Raspberry.app (0.0.20 and older wrote it so; the agent rewrites it
     * to itself at its first start) — start the agent in the background without opening anything, as at login */
    int at_login = 0;
    for (int i = 1; i < argc; i++)
        if (strcmp(argv[i], "autostart") == 0) at_login = 1;
    if (wake_running_agent(!at_login)) return 0;
    /* <Raspberry.app>/Contents/MacOS/raspberry-dock → <Raspberry.app>/Contents/Helpers/Raspberry Agent.app */
    char exe[PATH_MAX], real[PATH_MAX], agent[PATH_MAX];
    uint32_t size = sizeof exe;
    if (_NSGetExecutablePath(exe, &size) != 0 || realpath(exe, real) == NULL) return 1;
    char *macos = dirname(real);                         /* …/Contents/MacOS */
    char contents[PATH_MAX];
    strncpy(contents, dirname(macos), sizeof contents - 1);
    contents[sizeof contents - 1] = '\0';
    snprintf(agent, sizeof agent, "%s/Helpers/Raspberry Agent.app", contents);
    execl("/usr/bin/open", "open", "-g", agent, "--args", at_login ? "autostart" : "--open", (char *)NULL);
    return 1;
}
