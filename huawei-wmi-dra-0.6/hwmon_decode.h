/* SPDX-License-Identifier: GPL-2.0 */
#ifndef HUAWEI_WMI_HWMON_DECODE_H
#define HUAWEI_WMI_HWMON_DECODE_H

static inline long huawei_wmi_decode_battery_temp(u8 sign, u8 tem1)
{
	return (sign ? (s8)tem1 : tem1) * 1000;
}

#endif
