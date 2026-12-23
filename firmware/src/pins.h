// Pico pin assignments. "GPn" is the GPIO number used in
// code; the physical pin number on the Pico board is given for wiring.
// If you change a pin here, update docs/wiring.md in the same commit.
#ifndef PINS_H
#define PINS_H

#include <stdint.h>

namespace pins {

// Speedometer X27 through TB6612 #1 (the v1 driver, 2026-11-07). Index 0..3 = coil_bits()
// bit0..bit3. Coil A on A01/A02, coil B on B01/B02; STBY, PWMA, PWMB tied to 3V3.
//   GP10 (phys 14) -> TB6612 #1 AIN1   (L293D fallback: pin 2,  IN1)
//   GP11 (phys 15) -> TB6612 #1 AIN2   (L293D fallback: pin 7,  IN2)
//   GP12 (phys 16) -> TB6612 #1 BIN1   (L293D fallback: pin 10, IN3)
//   GP13 (phys 17) -> TB6612 #1 BIN2   (L293D fallback: pin 15, IN4)
constexpr uint8_t SPEEDO[4] = {10, 11, 12, 13};

// Tachometer X27 through TB6612 #2, same order.
//   GP14 (phys 19) -> TB6612 #2 AIN1
//   GP15 (phys 20) -> TB6612 #2 AIN2
//   GP16 (phys 21) -> TB6612 #2 BIN1
//   GP17 (phys 22) -> TB6612 #2 BIN2
constexpr uint8_t TACH[4] = {14, 15, 16, 17};

// OLED on I2C0 (the `Wire` object). 3.3 V logic; the OLED module's own pull-ups
// are normally enough.
constexpr uint8_t OLED_SDA = 4;  // GP4 (phys 6)
constexpr uint8_t OLED_SCL = 5;  // GP5 (phys 7)

// WS2812B ring data in. The ring itself is powered from VBUS (5 V, phys 40).
constexpr uint8_t LED_DATA = 22;  // GP22 (phys 29)

}  // namespace pins

#endif  // PINS_H
