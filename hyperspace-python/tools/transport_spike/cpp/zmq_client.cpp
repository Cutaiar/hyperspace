// A minimal C++ client over ZeroMQ (cppzmq), standing in for the DAW plugin.
//
//   zmq_client ENDPOINT_FILE N_BATCHES FEED_SECONDS
//
// Checks a wrong token is refused, says hello, sends N batches one after
// another, then follows its fast feed for FEED_SECONDS. Prints one JSON line.
#include "common.h"

#include <zmq.hpp>

#include <iostream>

using spike::json;

static json call(zmq::socket_t& s, const json& msg) {
  std::string out = msg.dump();
  s.send(zmq::buffer(out), zmq::send_flags::none);
  zmq::message_t reply;
  if (!s.recv(reply, zmq::recv_flags::none)) throw std::runtime_error("no reply");
  return json::parse(reply.to_string_view());
}

int main(int argc, char** argv) {
  if (argc < 4) return 2;
  json disc = spike::read_discovery(argv[1]);
  int n = std::atoi(argv[2]);
  double seconds = std::atof(argv[3]);
  zmq::context_t ctx;
  json result;

  {
    zmq::socket_t bad(ctx, zmq::socket_type::dealer);
    bad.set(zmq::sockopt::linger, 0);
    bad.connect(disc["cmd"].get<std::string>());
    result["bad_token"] = call(bad, spike::hello(std::string(32, '0')))["op"];
  }

  zmq::socket_t cmd(ctx, zmq::socket_type::dealer);
  cmd.set(zmq::sockopt::linger, 0);
  cmd.connect(disc["cmd"].get<std::string>());
  json welcome = call(cmd, spike::hello(disc["token"]));
  if (welcome["op"] != "welcome") {
    std::cout << json{{"error", welcome}}.dump() << "\n";
    return 1;
  }
  std::string session = welcome["session"];

  std::vector<double> rtt_us;
  for (int i = 1; i <= n; ++i) {
    int64_t t = spike::now_ns();
    json r = call(cmd, spike::batch(i));
    rtt_us.push_back((spike::now_ns() - t) / 1e3);
    if (r["id"] != i) return 1;
  }
  result["rtt_us"] = spike::percentiles(rtt_us);

  if (seconds > 0) {
    zmq::socket_t feed(ctx, zmq::socket_type::sub);
    feed.set(zmq::sockopt::conflate, 1);
    feed.set(zmq::sockopt::linger, 0);
    feed.connect(disc["feed"].get<std::string>());
    feed.set(zmq::sockopt::subscribe, session);
    call(cmd, {{"op", "subscribe"}, {"id", 0}, {"ids", spike::feed_ids()}});
    std::vector<std::pair<int64_t, int64_t>> arrivals;
    int64_t end = spike::now_ns() + int64_t(seconds * 1e9);
    zmq::pollitem_t items[] = {{feed.handle(), 0, ZMQ_POLLIN, 0}};
    while (spike::now_ns() < end) {
      zmq::poll(items, 1, std::chrono::milliseconds(50));
      zmq::message_t m;
      while (feed.recv(m, zmq::recv_flags::dontwait)) {
        auto body = m.to_string_view().substr(session.size());
        arrivals.emplace_back(spike::now_ns(), json::parse(body)["frame"].get<int64_t>());
      }
    }
    result["feed"] = spike::feed_summary(arrivals);
  }
  std::cout << result.dump() << "\n";
  return 0;
}
