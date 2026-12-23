#include "gauge_ui.h"

#include <math.h>
#include <stdio.h>

namespace gauge_ui {
namespace {

// Fonts. All are U8g2 "_tr" (transparent, ASCII 32-127) variants, so R and N
// exist in the big gear font (the "_tn" variants are digits only).
#define GEAR_FONT u8g2_font_logisoso42_tr   // gear digit: 42 px cap height
#define MPH_FONT u8g2_font_helvB12_tr       // speed number
#define UNIT_FONT u8g2_font_6x10_tr         // "mph", small captions
#define TITLE_FONT u8g2_font_helvB14_tr     // splash title, NO SIGNAL
#define TARGET_FONT u8g2_font_helvB18_tn    // downshift target gear (digits only)
#define SHIFT_NUM_FONT u8g2_font_helvB08_tr // upshift / downshift rpm numbers

constexpr int W = 128;

// Gear box: the top 46 rows. The mph line sits below it (rows 50-62).
constexpr int GEAR_BOX_Y = 0;
constexpr int GEAR_BOX_H = 46;
constexpr int GEAR_BOX_R = 6;   // corner radius of the inverted (gear-change flash) box
constexpr int MPH_BASELINE = 62;  // 1 px margin: some modules clip the edge rows
constexpr int MPH_UNIT_GAP = 3;  // px between the number and "mph"

// Column between the gear and the target gear (5e), 27 px wide (the widest number, "12.5k"):
// upshift number on top, shift arrow in the middle, downshift number below. Fixed, so nothing
// moves when one of them comes or goes. Only "10" is wide enough to have to move left for it.
constexpr int COLUMN_LEFT = 83;
constexpr int COLUMN_CENTER = 96;
constexpr int COLUMN_GAP = 3;  // minimum px between the gear and the column
constexpr int UP_BASELINE = 11;    // rows 3-10: 3 px clear of the arrow
constexpr int DOWN_BASELINE = 44;  // rows 36-43: 3 px clear of the arrow, inside the gear box

// Shift arrow: 16 px wide, 18 px tall (8 px head, 6 x 10 px stem), centred in the column and
// on the gear box. The target gear is right-aligned at TARGET_RIGHT.
constexpr int ARROW_W = 16;
constexpr int TARGET_RIGHT = 126;
constexpr int TARGET_BASELINE = 32;  // 18 px digits, centred on the 46-row gear box

// Car logo (5f): at most 44 x 44, centred in the zone x = 2..45 and on the gear box.
constexpr int LOGO_ZONE_X = 2;
constexpr int LOGO_ZONE_W = 44;
constexpr int8_t GEAR_TOO_WIDE_FOR_LOGO = 10;

void draw_arrow(U8G2& d, int x, int cy, bool up) {
  if (up) {
    d.drawTriangle(x, cy - 1, x + ARROW_W / 2, cy - 9, x + ARROW_W, cy - 1);
    d.drawBox(x + 5, cy - 1, 6, 10);
  } else {
    d.drawTriangle(x, cy + 1, x + ARROW_W / 2, cy + 9, x + ARROW_W, cy + 1);
    d.drawBox(x + 5, cy - 9, 6, 10);
  }
}

void draw_centered(U8G2& d, int y_baseline, const char* s) {
  int w = d.getStrWidth(s);
  d.drawStr((W - w) / 2, y_baseline, s);
}

// "9.5k", centred in the column. tenths = 0: nothing.
void draw_shift_number(U8G2& d, int y_baseline, int16_t tenths) {
  if (tenths <= 0) return;
  char s[8];
  snprintf(s, sizeof s, "%d.%dk", tenths / 10, tenths % 10);
  d.drawStr(COLUMN_CENTER - d.getStrWidth(s) / 2, y_baseline, s);
}

}  // namespace

const char* gear_text(int8_t gear) {
  static const char* const kDigits[] = {"1", "2", "3", "4", "5",
                                        "6", "7", "8", "9", "10"};
  if (gear == -1) return "R";
  if (gear == 0) return "N";
  if (gear >= 1 && gear <= 10) return kDigits[gear - 1];
  return "-";
}

int32_t display_mph(int32_t speed_mph_x10) {
  if (speed_mph_x10 <= 0) return 0;
  int32_t mph = (speed_mph_x10 + 5) / 10;
  return mph > 999 ? 999 : mph;
}

int16_t krpm_tenths(double rpm) {
  if (!(rpm > 0.0)) return 0;
  const double tenths = floor(rpm / 100.0 + 0.5);
  return tenths > 999.0 ? 999 : static_cast<int16_t>(tenths);
}

void draw_splash(U8G2& d, const char* fw_version) {
  d.clearBuffer();
  d.setDrawColor(1);
  d.setFontMode(1);

  // Small gauge icon: upper half-dial with ticks and a needle at ~2 o'clock.
  const int cx = 64, cy = 27, r = 17;
  d.drawCircle(cx, cy, r, U8G2_DRAW_UPPER_LEFT | U8G2_DRAW_UPPER_RIGHT);
  d.drawHLine(cx - r - 3, cy, 4);   // 0 tick
  d.drawHLine(cx + r, cy, 4);       // max tick
  d.drawVLine(cx, cy - r - 3, 4);   // mid tick
  d.drawLine(cx, cy, cx + 11, cy - 11);
  d.drawDisc(cx, cy, 2);

  d.setFont(TITLE_FONT);
  draw_centered(d, 48, "SIM GAUGE");

  char buf[32];
  snprintf(buf, sizeof buf, "fw %s", fw_version ? fw_version : "?");
  d.setFont(UNIT_FONT);
  draw_centered(d, 62, buf);
}

int boot_bar_pos(uint32_t t_ms, uint32_t bar_ms) {
  // Bar centre along the diagonal, in px: -2.5 .. L + 2.5 (L = 141.77), as an int key.
  if (bar_ms == 0 || t_ms >= bar_ms) return 1000;
  const float L = sqrtf(127.0f * 127.0f + 63.0f * 63.0f);
  return static_cast<int>(floorf(-2.5f + (L + 5.0f) * static_cast<float>(t_ms) / static_cast<float>(bar_ms)));
}

void draw_boot_bar(U8G2& d, uint32_t t_ms, uint32_t bar_ms) {
  d.clearBuffer();
  d.setDrawColor(1);
  const int pos = boot_bar_pos(t_ms, bar_ms);
  if (pos >= 1000) return;
  // A pixel is on when its distance along the diagonal, s = (127 x + 63 (63 - y)) / L,
  // is within 2.5 px of the bar centre: one vertical run per column.
  const float L = sqrtf(127.0f * 127.0f + 63.0f * 63.0f);
  const float p = static_cast<float>(pos) + 0.5f;
  for (int x = 0; x < W; ++x) {
    const float lo = (p - 2.5f) * L - 127.0f * x, hi = (p + 2.5f) * L - 127.0f * x;
    int y0 = static_cast<int>(ceilf(63.0f - hi / 63.0f));
    int y1 = static_cast<int>(floorf(63.0f - lo / 63.0f));
    if (y0 < 0) y0 = 0;
    if (y1 > 63) y1 = 63;
    if (y1 >= y0) d.drawVLine(x, y0, y1 - y0 + 1);
  }
}

void draw_game(U8G2& d, const char* name) {
  d.clearBuffer();
  d.setDrawColor(1);
  d.setFontMode(1);
  if (!name || !*name) return;
  // Largest font that fits on one line, or on two split at a space.
  static const uint8_t* const kFonts[] = {u8g2_font_helvB18_tr, u8g2_font_helvB14_tr, u8g2_font_helvB12_tr,
                                          u8g2_font_helvB10_tr, u8g2_font_6x10_tr};
  const int max_w = W - 4;
  char a[32], b[32];
  for (const uint8_t* f : kFonts) {
    d.setFont(f);
    const int h = d.getAscent();
    if (d.getStrWidth(name) <= max_w) {
      draw_centered(d, 32 + h / 2, name);
      return;
    }
    // Last space whose first half fits.
    int split = -1;
    for (int i = 0; name[i] && i < 31; ++i) {
      if (name[i] != ' ') continue;
      snprintf(a, sizeof a, "%.*s", i, name);
      snprintf(b, sizeof b, "%s", name + i + 1);
      if (d.getStrWidth(a) <= max_w && d.getStrWidth(b) <= max_w) split = i;
    }
    if (split >= 0) {
      snprintf(a, sizeof a, "%.*s", split, name);
      snprintf(b, sizeof b, "%s", name + split + 1);
      const int gap = h / 2 + 2;
      draw_centered(d, 32 - gap / 2 - 1, a);
      draw_centered(d, 32 + h + gap / 2 - 1, b);
      return;
    }
  }
  draw_centered(d, 36, name);  // smallest font, clipped
}

uint8_t no_signal_key(uint32_t now_ms) {
  return static_cast<uint8_t>((now_ms / 60000u) % 4u);
}

void draw_no_signal(U8G2& d, uint32_t now_ms) {
  // Anti burn-in drift: one of four positions, changing once a minute.
  static const int8_t kDx[4] = {0, 2, 0, -2};
  static const int8_t kDy[4] = {0, 1, 2, 1};
  const uint8_t k = no_signal_key(now_ms);
  const int dy = kDy[k] - 1;

  d.clearBuffer();
  d.setDrawColor(1);
  d.setFontMode(1);

  d.setFont(TITLE_FONT);
  int w = d.getStrWidth("NO SIGNAL");
  d.drawStr((W - w) / 2 + kDx[k], 33 + dy, "NO SIGNAL");

  d.setFont(UNIT_FONT);
  w = d.getStrWidth("waiting for PC");
  d.drawStr((W - w) / 2 + kDx[k], 49 + dy, "waiting for PC");
}

void draw_live(U8G2& d, int8_t gear, int32_t speed_mph_x10, bool flash, int8_t hint,
               int8_t target, int16_t up_tenths, int16_t down_tenths, const uint8_t* logo,
               uint8_t logo_w, uint8_t logo_h) {
  d.clearBuffer();
  d.setFontMode(1);

  // Gear, centered in the gear box.
  d.setFont(GEAR_FONT);
  const char* g = gear_text(gear);
  const int gw = d.getStrWidth(g);
  const int ascent = d.getAscent();
  const int gy = GEAR_BOX_Y + (GEAR_BOX_H + ascent) / 2;

  // Downshift target text (drawn last).
  const bool show_target = hint < 0 && target >= 1 && target <= 9;
  char t[3] = "";
  int tx = W;
  if (show_target) {
    snprintf(t, sizeof t, "%d", static_cast<int>(target));
    d.setFont(TARGET_FONT);
    tx = TARGET_RIGHT - d.getStrWidth(t);
    d.setFont(GEAR_FONT);
  }
  // Centred, except that "10" moves left to clear the column (always, so it doesn't jump).
  int gx = (W - gw) / 2;
  const int over = gx + gw + COLUMN_GAP - COLUMN_LEFT;
  if (over > 0) gx -= over;

  if (flash) {
    d.setDrawColor(1);
    d.drawRBox(0, GEAR_BOX_Y, W, GEAR_BOX_H, GEAR_BOX_R);
    d.setDrawColor(0);
    d.drawStr(gx, gy, g);
  } else {
    d.setDrawColor(1);
    d.drawStr(gx, gy, g);
  }
  // Logo, shift numbers, arrow and downshift target, in the gear's colour (black on the white flash box).
  if (logo && logo_w && logo_h && gear != GEAR_TOO_WIDE_FOR_LOGO) {
    d.setBitmapMode(1);
    d.drawBitmap(LOGO_ZONE_X + (LOGO_ZONE_W - logo_w) / 2, GEAR_BOX_Y + (GEAR_BOX_H - logo_h) / 2, (logo_w + 7) / 8,
                 logo_h, logo);
  }
  d.setFont(SHIFT_NUM_FONT);
  draw_shift_number(d, UP_BASELINE, up_tenths);
  draw_shift_number(d, DOWN_BASELINE, down_tenths);
  if (hint != 0) draw_arrow(d, COLUMN_CENTER - ARROW_W / 2, GEAR_BOX_Y + GEAR_BOX_H / 2, hint > 0);
  if (show_target) {
    d.setFont(TARGET_FONT);
    d.drawStr(tx, TARGET_BASELINE, t);
  }
  d.setDrawColor(1);

  // Speed: "123 mph", centered as a group.
  char num[8];
  snprintf(num, sizeof num, "%ld", static_cast<long>(display_mph(speed_mph_x10)));
  d.setFont(MPH_FONT);
  const int nw = d.getStrWidth(num);
  d.setFont(UNIT_FONT);
  const int uw = d.getStrWidth("mph");
  const int x0 = (W - (nw + MPH_UNIT_GAP + uw)) / 2;
  d.setFont(MPH_FONT);
  d.drawStr(x0, MPH_BASELINE, num);
  d.setFont(UNIT_FONT);
  d.drawStr(x0 + nw + MPH_UNIT_GAP, MPH_BASELINE, "mph");
}

}  // namespace gauge_ui
