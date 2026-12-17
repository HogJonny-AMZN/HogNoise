/* The C driver (the C interface's spec, S8.3): reads the case list tests/drivers.rs writes, runs each case through
 * hog_noise.h, and writes each output as raw little-endian float32. Any status but OK prints the case, the status and
 * the message to stderr and exits 2; a case list it cannot read exits 4. C99, and C11 on MSVC, which has no C99 mode. */
#ifdef _MSC_VER
#define _CRT_SECURE_NO_WARNINGS
#endif

#include <errno.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "hog_noise.h"

#define LINE_MAX_LEN 8192
#define WORDS_MAX 16

static const char *current = "(before the cases)";

static void check(hog_noise_status status, const char *call) {
    if (status != HOG_NOISE_OK) {
        fprintf(stderr, "%s: %s: status %d: %s\n", current, call, (int)status, hog_noise_last_error());
        exit(2);
    }
}

static void bad_list(const char *what, const char *detail) {
    fprintf(stderr, "the case list, at %s: %s: %s\n", current, what, detail);
    exit(4);
}

static void *allocate(size_t count, size_t size) {
    void *p = calloc(count == 0 ? 1 : count, size);
    if (p == NULL) {
        bad_list("out of memory", "calloc");
    }
    return p;
}

/* A list word that is a whole number in range: strtoll and strtoull refuse neither trailing text nor overflow on their
 * own, so the end and errno are read. */
static int64_t parse_int(const char *word) {
    char *end = NULL;
    long long v;
    errno = 0;
    v = strtoll(word, &end, 10);
    if (end == word || *end != '\0' || errno == ERANGE) {
        bad_list("not an integer", word);
    }
    return (int64_t)v;
}

static size_t parse_size(const char *word) {
    char *end = NULL;
    unsigned long long v;
    errno = 0;
    v = strtoull(word, &end, 10);
    if (end == word || *end != '\0' || word[0] == '-' || errno == ERANGE) {
        bad_list("not a size", word);
    }
    return (size_t)v;
}

/* A float crosses as its f64's 16 lowercase hex digits, never as decimal text. */
static double parse_hex(const char *word) {
    char *end = NULL;
    uint64_t bits;
    double v;
    if (strlen(word) != 16) {
        bad_list("not 16 hex digits", word);
    }
    bits = (uint64_t)strtoull(word, &end, 16);
    if (*end != '\0') {
        bad_list("not 16 hex digits", word);
    }
    memcpy(&v, &bits, sizeof v);
    return v;
}

static size_t split(char *line, char **words) {
    size_t n = 0;
    char *w = strtok(line, " \r\n");
    while (w != NULL && n < WORDS_MAX) {
        words[n++] = w;
        w = strtok(NULL, " \r\n");
    }
    return n;
}

static int dims_of(const char *kind) {
    return kind[strlen(kind) - 1] == '2' ? 2 : 3;
}

static void write_floats(const char *path, const float *values, size_t count) {
    FILE *f = fopen(path, "wb");
    if (f == NULL || fwrite(values, sizeof(float), count, f) != count || fclose(f) != 0) {
        bad_list("cannot write", path);
    }
}

/* The calls before the cases, so every name in S1 is used. */
static void before_the_cases(void) {
    hog_noise_params *params = NULL;
    hog_noise_sampler *sampler = NULL;
    double value = 0.0;
    const char *version = hog_noise_version();
    if (version == NULL || version[0] == '\0') {
        bad_list("hog_noise_version", "empty");
    }
    check(hog_noise_params_new(&params), "hog_noise_params_new");
    check(hog_noise_sampler_new(params, &sampler), "hog_noise_sampler_new");
    check(hog_noise_sample(sampler, 0.5, 0.25, 0.125, &value), "hog_noise_sample");
    if (strcmp(hog_noise_last_error(), "") != 0) {
        bad_list("hog_noise_last_error", "not empty after a success");
    }
    hog_noise_sampler_free(sampler);
    hog_noise_params_free(params);
    hog_noise_sampler_free(NULL);
    hog_noise_params_free(NULL);
}

typedef struct {
    char id[1024];
    char kind[16];
    char out[4096];
    size_t count;
    hog_noise_params *params;
    float *points;
    int has_grid;
    int64_t start[3];
    size_t shape[3];
    double scales[3];
} case_t;

static void run(case_t *c) {
    hog_noise_sampler *sampler = NULL;
    int dims = dims_of(c->kind);
    size_t n = c->count;
    size_t width = (strncmp(c->kind, "points", 6) == 0 || strcmp(c->kind, "grid") == 0) ? 1 : (size_t)dims;
    float *out = (float *)allocate(n * width, sizeof(float));
    const float *xs = c->points;
    const float *ys = c->points == NULL ? NULL : c->points + n;
    const float *zs = (c->points == NULL || dims < 3) ? NULL : c->points + 2 * n;
    float *noise = NULL;
    if ((c->points == NULL) != (strcmp(c->kind, "grid") == 0) || c->has_grid != (strcmp(c->kind, "grid") == 0)) {
        bad_list("a grid case takes a grid line, any other a points line", c->kind);
    }
    check(hog_noise_sampler_new(c->params, &sampler), "hog_noise_sampler_new");
    if (strcmp(c->kind, "points3") == 0) {
        check(hog_noise_sample_points(sampler, xs, ys, zs, n, out), "hog_noise_sample_points");
    } else if (strcmp(c->kind, "points2") == 0) {
        check(hog_noise_sample_points_2d(sampler, xs, ys, n, out), "hog_noise_sample_points_2d");
    } else if (strcmp(c->kind, "grad3") == 0) {
        noise = (float *)allocate(n, sizeof(float));
        check(hog_noise_sample_points_with_gradient(sampler, xs, ys, zs, n, noise, out),
              "hog_noise_sample_points_with_gradient");
    } else if (strcmp(c->kind, "grad2") == 0) {
        noise = (float *)allocate(n, sizeof(float));
        check(hog_noise_sample_points_with_gradient_2d(sampler, xs, ys, n, noise, out),
              "hog_noise_sample_points_with_gradient_2d");
    } else if (strcmp(c->kind, "grid") == 0) {
        check(hog_noise_sample_grid(sampler, c->start, c->shape, c->scales, out, n), "hog_noise_sample_grid");
    } else if (strcmp(c->kind, "warp3") == 0) {
        check(hog_noise_warp_points(sampler, xs, ys, zs, n, out), "hog_noise_warp_points");
    } else if (strcmp(c->kind, "warp2") == 0) {
        check(hog_noise_warp_points_2d(sampler, xs, ys, n, out), "hog_noise_warp_points_2d");
    } else {
        bad_list("an unknown kind", c->kind);
    }
    write_floats(c->out, out, n * width);
    free(noise);
    free(out);
    hog_noise_sampler_free(sampler);
}

int main(int argc, char **argv) {
    static char line[LINE_MAX_LEN];
    char *words[WORDS_MAX];
    case_t c;
    FILE *list;
    uint32_t one = 1;
    unsigned char first;
    memcpy(&first, &one, 1);
    if (first != 1) {
        bad_list("this driver writes little-endian float32", "a big-endian host");
    }
    if (argc != 2) {
        fprintf(stderr, "usage: %s <case list>\n", argv[0]);
        return 4;
    }
    before_the_cases();
    list = fopen(argv[1], "r");
    if (list == NULL) {
        bad_list("cannot open", argv[1]);
    }
    memset(&c, 0, sizeof c);
    while (fgets(line, sizeof line, list) != NULL) {
        size_t n = split(line, words);
        if (n == 0) {
            continue;
        }
        /* Every line but `case` belongs to an open case, and a case ends before the next begins */
        if ((strcmp(words[0], "case") == 0) != (c.params == NULL)) {
            bad_list(c.params == NULL ? "a line outside a case" : "a case before the last one's end", words[0]);
        }
        if (strcmp(words[0], "case") == 0 && n == 5) {
            memset(&c, 0, sizeof c);
            if (strlen(words[1]) >= sizeof c.id || strlen(words[2]) >= sizeof c.kind ||
                strlen(words[4]) >= sizeof c.out) {
                bad_list("a word too long", words[1]);
            }
            strcpy(c.id, words[1]);
            strcpy(c.kind, words[2]);
            c.count = parse_size(words[3]);
            strcpy(c.out, words[4]);
            current = c.id;
            check(hog_noise_params_new(&c.params), "hog_noise_params_new");
        } else if (strcmp(words[0], "field") == 0 && n == 4) {
            if (strcmp(words[2], "int") == 0) {
                check(hog_noise_params_set_int(c.params, words[1], parse_int(words[3])), "hog_noise_params_set_int");
            } else if (strcmp(words[2], "float") == 0) {
                check(hog_noise_params_set_float(c.params, words[1], parse_hex(words[3])),
                      "hog_noise_params_set_float");
            } else if (strcmp(words[2], "str") == 0) {
                check(hog_noise_params_set_str(c.params, words[1], words[3]), "hog_noise_params_set_str");
            } else {
                bad_list("an unknown field type", words[2]);
            }
        } else if (strcmp(words[0], "points") == 0 && n == 2) {
            size_t total = (size_t)dims_of(c.kind) * c.count;
            FILE *f = fopen(words[1], "rb");
            c.points = (float *)allocate(total, sizeof(float));
            if (f == NULL || fread(c.points, sizeof(float), total, f) != total || fclose(f) != 0) {
                bad_list("cannot read", words[1]);
            }
        } else if (strcmp(words[0], "grid") == 0 && n == 10) {
            int a;
            for (a = 0; a < 3; a++) {
                c.start[a] = parse_int(words[1 + a]);
                c.shape[a] = parse_size(words[4 + a]);
                c.scales[a] = parse_hex(words[7 + a]);
            }
            c.has_grid = 1;
        } else if (strcmp(words[0], "end") == 0 && n == 1) {
            run(&c);
            free(c.points);
            hog_noise_params_free(c.params);
            memset(&c, 0, sizeof c);
            current = "(between the cases)";
        } else {
            bad_list("an unknown line", words[0]);
        }
    }
    if (c.params != NULL) {
        bad_list("cut off inside a case", c.id);
    }
    if (ferror(list) || fclose(list) != 0) {
        bad_list("cannot read", argv[1]);
    }
    return 0;
}
