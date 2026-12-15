#define _POSIX_C_SOURCE 200809L

#include <stdio.h>
#include <string.h>
#include <sys/socket.h>
#include <sys/time.h>
#include <sys/un.h>
#include <unistd.h>

static int exchange(int fd, const char *command, char *reply, size_t capacity)
{
    size_t length = strlen(command);
    if (send(fd, command, length, MSG_NOSIGNAL) != (ssize_t)length)
    {
        perror(command);
        return -1;
    }
    ssize_t received = recv(fd, reply, capacity - 1, MSG_TRUNC);
    if (received < 0)
    {
        perror(command);
        return -1;
    }
    if (received == 0 || (size_t)received >= capacity)
    {
        fprintf(stderr, "%s: control socket closed or reply too large\n", command);
        return -1;
    }
    reply[received] = '\0';
    return 0;
}

static int setup(int fd, const char *command, char *reply, size_t capacity)
{
    if (exchange(fd, command, reply, capacity) < 0)
        return -1;
    if (strcmp(reply, "OK 0") == 0)
        return 0;
    fprintf(stderr, "%s: %s\n", command, reply);
    return -1;
}

int main(int argc, char **argv)
{
    const char *directory = argc == 2 ? argv[1] : "/var/lib/carplay";
    struct sockaddr_un address = { .sun_family = AF_UNIX };
    int length = snprintf(address.sun_path, sizeof(address.sun_path), "%s/control.sock", directory);
    if (argc > 2 || directory[0] != '/' || length < 0 || (size_t)length >= sizeof(address.sun_path))
    {
        fprintf(stderr, "Usage: %s [ABSOLUTE_STATE_DIRECTORY]\n", argv[0]);
        return 2;
    }

    int fd = socket(AF_UNIX, SOCK_SEQPACKET, 0);
    if (fd < 0)
    {
        perror("socket");
        return 1;
    }
    const struct timeval timeout = { .tv_sec = 2 };
    if (setsockopt(fd, SOL_SOCKET, SO_RCVTIMEO, &timeout, sizeof(timeout)) < 0 ||
        connect(fd, (const struct sockaddr *)&address, sizeof(address)) < 0)
    {
        perror(address.sun_path);
        close(fd);
        return 1;
    }

    char reply[2048], previous[2048] = "";
    if (exchange(fd, "VERSION", reply, sizeof(reply)) || strcmp(reply, "VERSION 2 STATE 1 CPV1"))
    {
        fprintf(stderr, "CarPlay IPC v2 required\n");
        close(fd);
        return 1;
    }
    if (setup(fd, "UI 1", reply, sizeof(reply)) == 0 &&
        setup(fd, "DISPLAY 800 480 30 2", reply, sizeof(reply)) == 0)
    {
        puts("HMI registered. Press Ctrl+C to release it.");
        while (exchange(fd, "STATUS", reply, sizeof(reply)) == 0)
        {
            if (strncmp(reply, "STATE 1 ", 8) != 0)
            {
                fprintf(stderr, "Unsupported status: %s\n", reply);
                break;
            }
            if (strcmp(previous, reply) != 0)
            {
                puts(reply);
                fflush(stdout);
                strcpy(previous, reply);
            }
            sleep(1);
        }
    }
    close(fd);
    return 1;
}
