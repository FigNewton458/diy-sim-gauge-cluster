// The game the PC last announced (docs/protocol.md "G" line; docs/gauge_model.md 5d).
// The Pico can't tell which game is running, so the PC says, and the Pico saves it in
// flash to show on the next boot. Portable C++17, no Arduino headers, no allocation:
// the firmware copies the record to and from its EEPROM emulation.
#ifndef GAUGE_CORE_GAME_INFO_H
#define GAUGE_CORE_GAME_INFO_H

#include <stddef.h>
#include <stdint.h>

namespace gauge_core {

struct GameInfo {
    static constexpr size_t kMaxId = 8;     // [a-z0-9_], 1..8 chars, e.g. "fh6"
    static constexpr size_t kMaxName = 20;  // printable ASCII without ',', 1..20 chars

    char id[kMaxId + 1] = {};
    char name[kMaxName + 1] = {};

    bool valid() const;
    bool same_as(const GameInfo& o) const;

    // Sets id and name from [id, id_end) and [name, name_end); false (and unchanged)
    // if either breaks the rules above.
    bool set(const char* id_begin, const char* id_end, const char* name_begin, const char* name_end);
};

// Flash record: 'G', 'M', version 1, id (9 bytes, NUL padded), name (21 bytes, NUL
// padded), then a checksum byte (sum of the previous bytes, mod 256).
constexpr size_t kGameRecordBytes = 3 + (GameInfo::kMaxId + 1) + (GameInfo::kMaxName + 1) + 1;

void encode_game(const GameInfo& g, uint8_t* out);  // writes kGameRecordBytes
// False for anything that isn't a valid record (blank flash reads 0xFF: no game yet).
bool decode_game(const uint8_t* in, GameInfo& out);

}  // namespace gauge_core

#endif  // GAUGE_CORE_GAME_INFO_H
