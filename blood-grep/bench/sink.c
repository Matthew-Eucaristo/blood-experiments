#define _GNU_SOURCE
#include <fcntl.h>
#include <stdio.h>
#include <unistd.h>

/* Run argv with stdout bound to an unlinked regular file.
   GNU grep 3.11 treats stdout=/dev/null as permission to stop after the
   first match, even for -c/-l. A regular-file sink forces a full scan. */
int main(int argc, char **argv) {
    if (argc < 2) {
        fprintf(stderr, "usage: sink CMD [ARG...]\n");
        return 2;
    }
    int fd = open("/tmp", O_TMPFILE | O_WRONLY, 0600);
    if (fd < 0) {
        perror("open O_TMPFILE");
        return 2;
    }
    if (dup2(fd, STDOUT_FILENO) < 0) {
        perror("dup2");
        return 2;
    }
    close(fd);
    execvp(argv[1], argv + 1);
    perror("execvp");
    return 127;
}
