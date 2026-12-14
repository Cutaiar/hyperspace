// A minimal C++ client over gRPC (grpc++), standing in for the DAW plugin.
//
//   grpc_client ENDPOINT_FILE N_BATCHES FEED_SECONDS
//
// Checks a wrong token is refused, says hello, sends N batches one after
// another, then follows its fast feed for FEED_SECONDS. Prints one JSON line.
#include "common.h"

#include <grpcpp/grpcpp.h>

#include "control.grpc.pb.h"

#include <iostream>

using spike::json;
namespace pb = hyperspace::control::v1;

static json call(pb::Control::Stub& stub, const std::string& session, const json& msg) {
  grpc::ClientContext ctx;
  if (!session.empty()) ctx.AddMetadata("x-session", session);
  ctx.set_wait_for_ready(true);
  pb::Msg req, reply;
  req.set_body(msg.dump());
  grpc::Status st = stub.Call(&ctx, req, &reply);
  if (!st.ok()) throw std::runtime_error(st.error_message());
  return json::parse(reply.body());
}

int main(int argc, char** argv) {
  if (argc < 4) return 2;
  json disc = spike::read_discovery(argv[1]);
  int n = std::atoi(argv[2]);
  double seconds = std::atof(argv[3]);
  auto channel = grpc::CreateChannel(disc["target"].get<std::string>(), grpc::InsecureChannelCredentials());
  auto stub = pb::Control::NewStub(channel);
  json result;

  result["bad_token"] = call(*stub, "", spike::hello(std::string(32, '0')))["op"];
  json welcome = call(*stub, "", spike::hello(disc["token"]));
  if (welcome["op"] != "welcome") {
    std::cout << json{{"error", welcome}}.dump() << "\n";
    return 1;
  }
  std::string session = welcome["session"];

  std::vector<double> rtt_us;
  for (int i = 1; i <= n; ++i) {
    int64_t t = spike::now_ns();
    json r = call(*stub, session, spike::batch(i));
    rtt_us.push_back((spike::now_ns() - t) / 1e3);
    if (r["id"] != i) return 1;
  }
  result["rtt_us"] = spike::percentiles(rtt_us);

  if (seconds > 0) {
    call(*stub, session, {{"op", "subscribe"}, {"id", 0}, {"ids", spike::feed_ids()}});
    grpc::ClientContext ctx;
    ctx.AddMetadata("x-session", session);
    ctx.set_deadline(std::chrono::system_clock::now() +
                     std::chrono::milliseconds(int64_t(seconds * 1000)));
    pb::Msg req, m;
    auto reader = stub->Feed(&ctx, req);
    std::vector<std::pair<int64_t, int64_t>> arrivals;
    while (reader->Read(&m)) {
      arrivals.emplace_back(spike::now_ns(), json::parse(m.body())["frame"].get<int64_t>());
    }
    reader->Finish();
    result["feed"] = spike::feed_summary(arrivals);
  }
  std::cout << result.dump() << "\n";
  return 0;
}
