#include <stdint.h>
#include <stdio.h>

typedef int8_t s8;
typedef uint8_t u8;

#include "../huawei-wmi-dra-0.6/hwmon_decode.h"

static int check(u8 sign, u8 raw, long expected)
{
	long actual = huawei_wmi_decode_battery_temp(sign, raw);

	if (actual == expected)
		return 0;
	fprintf(stderr, "sign=%u raw=%u: got %ld, expected %ld\n",
		sign, raw, actual, expected);
	return 1;
}

int main(void)
{
	int failures = 0;

	failures += check(0, 28, 28000);
	failures += check(0, 0xff, 255000);
	failures += check(1, 0xfb, -5000);
	failures += check(1, 0xff, -1000);
	failures += check(0x80, 0xf6, -10000);
	return failures ? 1 : 0;
}
