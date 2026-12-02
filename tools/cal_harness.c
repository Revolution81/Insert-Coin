// Build (Linux): clone github.com/MicrochipTech/cryptoauthlib, then
//   cmake <cal> -DATCA_BUILD_SHARED_LIBS=ON -DATCA_HAL_I2C=OFF && make cryptoauth
//   gcc -o harness tools/cal_harness.c -I<cal>/lib -I<build>/lib -L<build>/lib -lcryptoauth
// and run the tests with CZ_CAL_HARNESS=./harness.
// Reference outputs from CryptoAuthLib's host maths, for tests/test_atecc_proto.py.
#include <stdio.h>
#include <string.h>
#include <stdlib.h>
#include "cryptoauthlib.h"
#include "host/atca_host.h"

static void hex2(const char *h, uint8_t *out, size_t n) { for (size_t i = 0; i < n; i++) sscanf(h + 2*i, "%2hhx", &out[i]); }
static void out(const uint8_t *b, size_t n) { for (size_t i = 0; i < n; i++) printf("%02x", b[i]); printf("\n"); }

int main(int argc, char **argv) {
    char line[4096];
    while (fgets(line, sizeof line, stdin)) {
        char cmd[32], a[700], b[700], c[700], d[700], e[700];
        int n = sscanf(line, "%31s %699s %699s %699s %699s %699s", cmd, a, b, c, d, e);
        atca_temp_key_t tk; memset(&tk, 0, sizeof tk);
        uint8_t r[32], x1[64], x2[64], x3[64], sn[9];
        if (!strcmp(cmd, "nonce")) {                 // rand numin mode
            hex2(a, x1, 32); hex2(b, x2, 20);
            atca_nonce_in_out_t p = {0}; p.mode = (uint8_t)strtol(c, 0, 16); p.zero = 0;
            p.num_in = x2; p.rand_out = x1; p.temp_key = &tk;
            atcah_nonce(&p); out(tk.value, 32);
        } else if (!strcmp(cmd, "gendig")) {         // value slot sn tempkey
            hex2(a, x1, 32); hex2(c, sn, 9); hex2(d, tk.value, 32); tk.valid = 1;
            atca_gen_dig_in_out_t p = {0}; p.zone = 2; p.key_id = (uint16_t)atoi(b);
            p.sn = sn; p.stored_value = x1; p.temp_key = &tk;
            atcah_gen_dig(&p); out(tk.value, 32);
        } else if (!strcmp(cmd, "gendigc")) {        // counter value sn tempkey
            hex2(c, sn, 9); hex2(d, tk.value, 32); tk.valid = 1;
            atca_gen_dig_in_out_t p = {0}; p.zone = 4; p.key_id = (uint16_t)atoi(a);
            p.counter = (uint32_t)strtoul(b, 0, 10); p.sn = sn; p.temp_key = &tk;
            atcah_gen_dig(&p); out(tk.value, 32);
        } else if (!strcmp(cmd, "checkmac")) {       // slotkey tempkey otherdata sn
            hex2(a, x1, 32); hex2(b, tk.value, 32); hex2(c, x3, 13); hex2(d, sn, 9);
            tk.valid = 1; tk.source_flag = 0;
            atca_check_mac_in_out_t p = {0}; p.mode = 0x01; p.key_id = 1; p.sn = sn;
            p.client_resp = r; p.other_data = x3; p.slot_key = x1; p.temp_key = &tk;
            atcah_check_mac(&p); out(r, 32);
        } else if (!strcmp(cmd, "mac")) {            // mode keyid block1 tempkey sn
            hex2(c, x1, 32); hex2(d, tk.value, 32); hex2(e, sn, 9); tk.valid = 1; tk.source_flag = 0;
            atca_mac_in_out_t p = {0}; p.mode = (uint8_t)strtol(a, 0, 16); p.key_id = (uint16_t)atoi(b);
            p.key = x1; p.challenge = x1; p.sn = sn; p.response = r; p.temp_key = &tk;
            atcah_mac(&p); out(r, 32);
        } else if (!strcmp(cmd, "writemac")) {       // tempkey p1 p2 sn data
            hex2(a, tk.value, 32); hex2(d, sn, 9); hex2(e, x1, 32); tk.valid = 1;
            uint8_t enc[32];
            atca_write_mac_in_out_t p = {0}; p.zone = (uint8_t)strtol(b, 0, 16); p.key_id = (uint16_t)strtol(c, 0, 16);
            p.sn = sn; p.input_data = x1; p.encrypted_data = enc; p.auth_mac = r; p.temp_key = &tk;
            atcah_write_auth_mac(&p); for (int i = 0; i < 32; i++) printf("%02x", enc[i]); printf(" "); out(r, 32);
        } else if (!strcmp(cmd, "cmatch")) {
            uint8_t v[8]; atcah_encode_counter_match((uint32_t)strtoul(a, 0, 10), v); out(v, 8);
        }
        fflush(stdout);
    }
    return 0;
}
