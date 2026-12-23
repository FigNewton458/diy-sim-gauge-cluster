// Host-side OLED preview: renders the real firmware/lib/gauge_ui code into
// U8g2's in-memory frame buffer (no display attached) and prints each frame.
// The gear-change flash comes from the real gauge_core::GearFlash, fed the same
// way the firmware feeds it (firmware/src/main.cpp).
//
// Built and driven by build_preview.py. Reads commands from stdin, one per line:
//   splash <fw_version>
//   bootbar <t_ms> <bar_ms>       boot bar sweep frame (docs/gauge_model.md 5d)
//   game <name...>                 boot game-name screen
//   nosig <now_ms>                 also resets the GearFlash (firmware: entering IDLE)
//   live <gear> <speed_mph_x10> <flash 0|1> [<hint> [<target> [<up_rpm> [<down_rpm>]]]]
//                                  static frame, flash given explicitly; optional shift
//                                  arrow (1 up, -1 down), downshift target gear, shift numbers
//   logolive <gear> <speed_mph_x10> <flash 0|1> <hint> <target> <up> <down> <w> <h> <hex>
//                                  live frame with a car logo (docs/gauge_model.md 5f)
//   feed <now_ms> <gear> <speed_mph_x10>       GearFlash.update() only (one
//                                  telemetry frame); prints "OK"
//   drive <now_ms> <gear> <speed_mph_x10>      GearFlash.update(), then draw_live
//                                  with flash = GearFlash.active(now_ms)
// GearFlash gets speed as speed_mph_x10 / 10.0, exactly as firmware/src/main.cpp does.
// Each frame command prints one line: 1024 bytes of frame buffer as hex, in
// U8g2's native tile layout (8 pages x 128 columns; each byte is a vertical
// strip of 8 pixels, LSB = top). `drive` appends " <flash 0|1>". Errors print a
// line starting with "ERR".
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include <U8g2lib.h>
#include <gauge_core/gear_flash.h>

#include "gauge_ui.h"

namespace {

uint8_t dummy_cb(u8x8_t*, uint8_t, uint8_t, void*) { return 1; }

// Same pattern as U8g2's Arduino constructors: a U8G2 subclass that runs one of
// the C setup functions. SSD1306 and SH1106 128x64 full-buffer setups use the
// same buffer layout, so either is a faithful preview.
class U8G2_PREVIEW : public U8G2 {
 public:
  U8G2_PREVIEW() {
    u8g2_Setup_ssd1306_128x64_noname_f(&u8g2, U8G2_R0, dummy_cb, dummy_cb);
  }
};

void dump(U8G2& d, int flash = -1) {
  const uint8_t* buf = d.getBufferPtr();
  const int n = 8 * d.getBufferTileWidth() * d.getBufferTileHeight();
  static const char hex[] = "0123456789abcdef";
  for (int i = 0; i < n; ++i) {
    putchar(hex[buf[i] >> 4]);
    putchar(hex[buf[i] & 15]);
  }
  if (flash >= 0) printf(" %d", flash);
  putchar('\n');
}

}  // namespace

int main() {
  U8G2_PREVIEW d;
  gauge_core::GearFlash gear_flash = gauge_core::GearFlash::from_config();
  char line[1024];
  while (fgets(line, sizeof line, stdin)) {
    char cmd[16] = {0};
    char arg[64] = {0};
    long a = 0, b = 0, c = 0;
    if (sscanf(line, "%15s", cmd) != 1) continue;
    if (strcmp(cmd, "splash") == 0 && sscanf(line, "%*s %63s", arg) == 1) {
      gauge_ui::draw_splash(d, arg);
    } else if (strcmp(cmd, "bootbar") == 0 && sscanf(line, "%*s %ld %ld", &a, &b) == 2) {
      gauge_ui::draw_boot_bar(d, static_cast<uint32_t>(a), static_cast<uint32_t>(b));
    } else if (strcmp(cmd, "game") == 0 && sscanf(line, "%*s %63[^\n]", arg) == 1) {
      gauge_ui::draw_game(d, arg);
    } else if (strcmp(cmd, "nosig") == 0 && sscanf(line, "%*s %ld", &a) == 1) {
      gear_flash.reset();
      gauge_ui::draw_no_signal(d, static_cast<uint32_t>(a));
    } else if (strcmp(cmd, "live") == 0 &&
               sscanf(line, "%*s %ld %ld %ld", &a, &b, &c) == 3) {
      long hint = 0, target = 0, up = 0, down = 0;
      sscanf(line, "%*s %*ld %*ld %*ld %ld %ld %ld %ld", &hint, &target, &up, &down);
      gauge_ui::draw_live(d, static_cast<int8_t>(a), static_cast<int32_t>(b), c != 0,
                          static_cast<int8_t>(hint), static_cast<int8_t>(target),
                          gauge_ui::krpm_tenths(up), gauge_ui::krpm_tenths(down));
    } else if (strcmp(cmd, "logolive") == 0) {
      long gear = 0, speed = 0, flash = 0, hint = 0, target = 0, up = 0, down = 0;
      int w = 0, h = 0, used = 0;
      static uint8_t logo[264];
      if (sscanf(line, "%*s %ld %ld %ld %ld %ld %ld %ld %d %d %n", &gear, &speed, &flash, &hint, &target, &up, &down, &w,
                 &h, &used) != 9 || w < 1 || h < 1 || (w + 7) / 8 * h > static_cast<int>(sizeof logo)) {
        printf("ERR bad command: %s", line);
        continue;
      }
      for (int i = 0; i < (w + 7) / 8 * h; ++i) {
        unsigned v = 0;
        sscanf(line + used + 2 * i, "%2x", &v);
        logo[i] = static_cast<uint8_t>(v);
      }
      gauge_ui::draw_live(d, static_cast<int8_t>(gear), static_cast<int32_t>(speed), flash != 0,
                          static_cast<int8_t>(hint), static_cast<int8_t>(target), static_cast<int16_t>(up),
                          static_cast<int16_t>(down), logo, static_cast<uint8_t>(w), static_cast<uint8_t>(h));
    } else if (strcmp(cmd, "feed") == 0 && sscanf(line, "%*s %ld %ld %ld", &a, &b, &c) == 3) {
      gear_flash.update(static_cast<int8_t>(b), c / 10.0, static_cast<uint32_t>(a));
      printf("OK\n");
      continue;
    } else if (strcmp(cmd, "drive") == 0 &&
               sscanf(line, "%*s %ld %ld %ld", &a, &b, &c) == 3) {
      const uint32_t now = static_cast<uint32_t>(a);
      gear_flash.update(static_cast<int8_t>(b), c / 10.0, now);
      const bool flash = gear_flash.active(now);
      gauge_ui::draw_live(d, static_cast<int8_t>(b), static_cast<int32_t>(c), flash);
      dump(d, flash ? 1 : 0);
      continue;
    } else {
      printf("ERR bad command: %s", line);
      continue;
    }
    dump(d);
  }
  return 0;
}
