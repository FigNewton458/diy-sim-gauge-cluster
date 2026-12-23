#include <gauge_core/game_info.h>

#include <string.h>

namespace gauge_core {

namespace {

bool id_char(char c) { return (c >= 'a' && c <= 'z') || (c >= '0' && c <= '9') || c == '_'; }
bool name_char(char c) { return c >= 0x20 && c <= 0x7E && c != ','; }

bool check(const char* s, size_t max_len, bool (*ok)(char)) {
    size_t n = 0;
    for (; n <= max_len && s[n]; ++n)
        if (!ok(s[n])) return false;
    return n >= 1 && n <= max_len;
}

}  // namespace

bool GameInfo::valid() const { return check(id, kMaxId, id_char) && check(name, kMaxName, name_char); }

bool GameInfo::same_as(const GameInfo& o) const { return strcmp(id, o.id) == 0 && strcmp(name, o.name) == 0; }

bool GameInfo::set(const char* id_begin, const char* id_end, const char* name_begin, const char* name_end) {
    const size_t ni = static_cast<size_t>(id_end - id_begin), nn = static_cast<size_t>(name_end - name_begin);
    if (ni < 1 || ni > kMaxId || nn < 1 || nn > kMaxName) return false;
    for (const char* p = id_begin; p < id_end; ++p)
        if (!id_char(*p)) return false;
    for (const char* p = name_begin; p < name_end; ++p)
        if (!name_char(*p)) return false;
    memset(id, 0, sizeof id);
    memset(name, 0, sizeof name);
    memcpy(id, id_begin, ni);
    memcpy(name, name_begin, nn);
    return true;
}

void encode_game(const GameInfo& g, uint8_t* out) {
    memset(out, 0, kGameRecordBytes);
    out[0] = 'G';
    out[1] = 'M';
    out[2] = 1;
    memcpy(out + 3, g.id, strnlen(g.id, GameInfo::kMaxId));
    memcpy(out + 3 + GameInfo::kMaxId + 1, g.name, strnlen(g.name, GameInfo::kMaxName));
    uint8_t sum = 0;
    for (size_t i = 0; i < kGameRecordBytes - 1; ++i) sum = static_cast<uint8_t>(sum + out[i]);
    out[kGameRecordBytes - 1] = sum;
}

bool decode_game(const uint8_t* in, GameInfo& out) {
    if (in[0] != 'G' || in[1] != 'M' || in[2] != 1) return false;
    uint8_t sum = 0;
    for (size_t i = 0; i < kGameRecordBytes - 1; ++i) sum = static_cast<uint8_t>(sum + in[i]);
    if (sum != in[kGameRecordBytes - 1]) return false;
    GameInfo g;
    memcpy(g.id, in + 3, GameInfo::kMaxId + 1);
    memcpy(g.name, in + 3 + GameInfo::kMaxId + 1, GameInfo::kMaxName + 1);
    g.id[GameInfo::kMaxId] = '\0';
    g.name[GameInfo::kMaxName] = '\0';
    if (!g.valid()) return false;
    out = g;
    return true;
}

}  // namespace gauge_core
