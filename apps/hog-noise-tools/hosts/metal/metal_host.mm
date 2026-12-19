// HogNoise tools: the Metal host harness, a STUB for the first CI run (the plan's Task 2): it opens the device and
// names it as the real one does, checks nothing at load, and replies with zeros, so the macOS tests are seen to fail.
// The real harness replaces it in the next push.

#import <Foundation/Foundation.h>
#import <Metal/Metal.h>

#include <memory>
#include <stdexcept>
#include <string>
#include <vector>

#include "../frames.h"

namespace {

struct Metal : frames::Backend {
    id<MTLDevice> device = nil;

    Metal() {
        device = MTLCreateSystemDefaultDevice();
        if (device == nil) throw frames::Unavailable("no Metal device");
        target = std::string(device.name.UTF8String) + " (Metal)";
    }

    void load(const frames::Bytes&, const std::vector<frames::Bytes>&) override {}

    std::vector<float> run(const frames::Request& r) override { return std::vector<float>(size_t(r.n) * r.width); }
};

std::unique_ptr<frames::Backend> open_backend(const std::string& api) {
    if (api == "metal") return std::make_unique<Metal>();
    throw std::runtime_error("unknown --api " + api + ": metal");
}

}  // namespace

int main(int argc, char** argv) { return frames::serve(argc, argv, open_backend); }
