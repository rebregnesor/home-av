#pragma once
// Marantz / Denon AVR serial protocol codec (pure functions, no I/O).
// Used by marantz-bridge.yaml. Keeps protocol knowledge out of the ESPHome wiring.

#include <cmath>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <string>

namespace marantz {

// Which receiver setting a status line refers to.
enum class Field : unsigned char {
  Unknown,
  Power,
  Mute,
  Volume,
  Input,
  SoundMode,
  Drc,
  DynamicVolume,
  DynamicEq,
  MultEq,
  ReferenceLevel,
  CinemaEq,
  ToneControl,
  Bass,
  Treble,
  Lfe,
  AudioDelay,
  LevelCenter,
  LevelSub,
};

struct Message {
  Field field{Field::Unknown};
  std::string value;  // payload after the prefix, CR stripped
};

inline bool starts_with(const std::string &s, const char *prefix) {
  return s.compare(0, std::strlen(prefix), prefix) == 0;
}

inline std::string strip(std::string line) {
  while (!line.empty() && (line.back() == '\r' || line.back() == '\n' || line.back() == ' '))
    line.pop_back();
  return line;
}

// Classify one CR-terminated line from the receiver.
// Order matters: more specific prefixes must come before shorter ones.
inline Message parse(const std::string &raw) {
  struct Rule {
    const char *prefix;
    Field field;
  };
  static const Rule RULES[] = {
      {"PSDYNVOL ", Field::DynamicVolume},
      {"PSDYNEQ ", Field::DynamicEq},
      {"PSMULTEQ:", Field::MultEq},
      {"PSREFLEV ", Field::ReferenceLevel},
      {"PSCINEMA EQ.", Field::CinemaEq},
      {"PSTONE CTRL ", Field::ToneControl},
      {"PSDRC ", Field::Drc},
      {"PSBAS ", Field::Bass},
      {"PSTRE ", Field::Treble},
      {"PSLFE ", Field::Lfe},
      {"PSDELAY ", Field::AudioDelay},
      {"CVSW ", Field::LevelSub},
      {"CVC ", Field::LevelCenter},
      {"MVMAX", Field::Unknown},  // max-volume report, ignored
      {"MV", Field::Volume},
      {"MU", Field::Mute},
      {"PW", Field::Power},
      {"SI", Field::Input},
      {"MS", Field::SoundMode},
  };
  const std::string line = strip(raw);
  for (const auto &r : RULES) {
    if (starts_with(line, r.prefix))
      return {r.field, line.substr(std::strlen(r.prefix))};
  }
  return {Field::Unknown, line};
}

// ---- numeric encodings -----------------------------------------------------

inline bool all_digits(const std::string &v) {
  if (v.empty())
    return false;
  for (char c : v)
    if (c < '0' || c > '9')
      return false;
  return true;
}

// "45" -> 45.0, "455" -> 45.5 (third digit is the half step)
inline bool decode_half_steps(const std::string &v, float &out) {
  if (!all_digits(v) || v.size() < 2 || v.size() > 3)
    return false;
  const int n = std::atoi(v.c_str());
  out = (v.size() == 3) ? n / 10.0f : static_cast<float>(n);
  return true;
}

// 45.0 -> "45", 45.5 -> "455" (snapped to 0.5)
inline std::string encode_half_steps(float x) {
  const int tenths = static_cast<int>(std::lround(x * 2.0f)) * 5;
  char buf[16];
  if (tenths % 10 == 0)
    std::snprintf(buf, sizeof buf, "%02d", tenths / 10);
  else
    std::snprintf(buf, sizeof buf, "%03d", tenths);
  return buf;
}

// Channel levels / bass / treble use 50 = 0 dB.
inline bool decode_db_around_50(const std::string &v, float &db) {
  float raw;
  if (!decode_half_steps(v, raw))
    return false;
  db = raw - 50.0f;
  return true;
}
inline std::string encode_db_around_50(float db) { return encode_half_steps(db + 50.0f); }

// LFE: "00" = 0 dB, "10" = -10 dB
inline bool decode_lfe(const std::string &v, float &db) {
  if (!all_digits(v))
    return false;
  db = -static_cast<float>(std::atoi(v.c_str()));
  return true;
}
inline std::string encode_lfe(float db) {
  char buf[16];
  std::snprintf(buf, sizeof buf, "%02d", static_cast<int>(std::lround(-db)));
  return buf;
}

// Audio delay: "000".."200" ms
inline bool decode_delay(const std::string &v, float &ms) {
  if (!all_digits(v))
    return false;
  ms = static_cast<float>(std::atoi(v.c_str()));
  return true;
}
inline std::string encode_delay(float ms) {
  char buf[16];
  std::snprintf(buf, sizeof buf, "%03d", static_cast<int>(std::lround(ms)));
  return buf;
}

// ---- name tables (protocol code <-> name shown in Home Assistant) ---------

struct Name {
  const char *code;
  const char *name;
};

// Adjust names to what is actually connected to each input.
static const Name INPUTS[] = {
    {"TV", "TV"},           {"BD", "Blu-ray"},        {"GAME", "Game"},
    {"CD", "CD"},           {"DVD", "DVD"},           {"MPLAY", "Media Player"},
    {"SAT/CBL", "SAT/CBL"}, {"AUX1", "AUX1"},         {"AUX2", "AUX2"},
    {"NET", "Network"},     {"BT", "Bluetooth"},      {"TUNER", "Tuner"},
    {"PHONO", "Phono"},
};

// Sound-mode commands. Verify NEURAL:X / DOLBY SURROUND against what the
// receiver reports (MS... line in the log) and adjust the codes if needed.
static const Name SOUND_MODES[] = {
    {"AUTO", "Auto"},
    {"MOVIE", "Movie"},
    {"MUSIC", "Music"},
    {"GAME", "Game"},
    {"DIRECT", "Direct"},
    {"PURE DIRECT", "Pure Direct"},
    {"STEREO", "Stereo"},
    {"MCH STEREO", "Multi Ch Stereo"},
    {"DOLBY SURROUND", "Dolby Surround"},
    {"NEURAL:X", "DTS Neural:X"},
};

template <size_t N> const char *name_for(const Name (&table)[N], const std::string &code) {
  for (const auto &e : table)
    if (code == e.code)
      return e.name;
  return nullptr;
}

template <size_t N> const char *code_for(const Name (&table)[N], const std::string &name) {
  for (const auto &e : table)
    if (name == e.name)
      return e.code;
  return nullptr;
}

}  // namespace marantz
