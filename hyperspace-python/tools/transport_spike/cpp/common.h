// Shared by the two C++ clients: the protocol's messages, the clock and the summary.
#pragma once

#include <nlohmann/json.hpp>

#include <algorithm>
#include <chrono>
#include <cstdint>
#include <cstdio>
#include <fstream>
#include <string>
#include <vector>

namespace spike {

using json = nlohmann::json;

inline const char* kProto = "hyperspace.control/1";

inline int64_t now_ns() {
  return std::chrono::duration_cast<std::chrono::nanoseconds>(
             std::chrono::steady_clock::now().time_since_epoch())
      .count();
}

inline json read_discovery(const std::string& path) {
  std::ifstream f(path);
  return json::parse(f);
}

inline json hello(const std::string& token) {
  return {{"op", "hello"}, {"proto", kProto}, {"token", token}, {"role", "plugin"}};
}

inline std::vector<std::string> feed_ids() {
  std::vector<std::string> ids;
  char buf[16];
  for (int i = 0; i < 200; ++i) {
    std::snprintf(buf, sizeof buf, "p.%04d", i);
    ids.emplace_back(buf);
  }
  return ids;
}

inline json batch(int id) {
  json cmds = json::array();
  for (int k = 0; k < 8; ++k) {
    char pid[16];
    std::snprintf(pid, sizeof pid, "p.%04d", (id * 7 + k) % 200);
    cmds.push_back({{"verb", "set"}, {"pid", pid}, {"value", (id % 100) / 100.0}});
  }
  return {{"op", "batch"}, {"id", id}, {"cmds", cmds}};
}

inline json percentiles(std::vector<double> xs) {
  if (xs.empty()) return json::object();
  std::sort(xs.begin(), xs.end());
  auto at = [&](double p) { return xs[std::min(xs.size() - 1, size_t(p / 100.0 * xs.size()))]; };
  return {{"p50", at(50)}, {"p99", at(99)}, {"p99.9", at(99.9)}, {"max", xs.back()}, {"n", xs.size()}};
}

// Feed arrivals as (arrival ns, frame): intervals in ms and frames skipped.
inline json feed_summary(const std::vector<std::pair<int64_t, int64_t>>& arrivals) {
  std::vector<double> gaps;
  int64_t skipped = 0;
  for (size_t i = 1; i < arrivals.size(); ++i) {
    gaps.push_back((arrivals[i].first - arrivals[i - 1].first) / 1e6);
    skipped += std::max<int64_t>(0, arrivals[i].second - arrivals[i - 1].second - 1);
  }
  return {{"feeds", arrivals.size()}, {"skipped_frames", skipped}, {"interval_ms", percentiles(gaps)}};
}

}  // namespace spike
