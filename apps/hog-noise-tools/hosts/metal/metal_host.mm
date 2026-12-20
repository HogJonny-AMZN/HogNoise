// HogNoise tools: the Metal host harness. noise.metal's five entry points, compiled offline by Apple's metal and
// metallib, loaded with newLibraryWithData and dispatched on the default Metal device (on CI's macOS runner, Apple's
// paravirtual GPU), written from hog_noise/shaders/README.md alone.
//
// The frames, the refusals and the loop are frames.h's, shared with the HLSL and Vulkan harnesses; this file is the
// one back end. Each init frame's program is the metallib itself, once per entry point, and the pipeline names its
// function by the entry point's own name: the README takes the names from manifest.json's msl.entry_points, which
// hog-noise's test_shaders.py holds to the identity map, so a renamed kernel fails there first. Every buffer is
// shared storage. Binding 7 is the MSL emitter's sizes buffer: four uint32, the byte lengths of the buffers at 2, 3, 4
// and 5, 0 for one not bound. Built by build.sh (clang++, ARC); the binary is gitignored.
//
// load and run each hold an autorelease pool, since frames::serve's loop is C++ with none and the command buffer and
// its encoder are autoreleased with their buffers. A C++ exception thrown through @autoreleasepool skips its pop, so
// each records its message inside the pool and throws it after the pool closes.

#import <Foundation/Foundation.h>
#import <Metal/Metal.h>

#include <cstdint>
#include <cstring>
#include <memory>
#include <optional>
#include <stdexcept>
#include <string>
#include <vector>

#include "../frames.h"

namespace {

using std::to_string;

std::string describe(NSError* error) {
    return error == nil ? "no description" : std::string(error.localizedDescription.UTF8String);
}

// the README's dispatch: 64 invocations per workgroup, along x
constexpr NSUInteger kWorkgroup = 64;

struct Metal : frames::Backend {
    id<MTLDevice> device = nil;
    id<MTLCommandQueue> queue = nil;
    id<MTLBuffer> tables = nil;
    std::vector<id<MTLComputePipelineState>> pipelines;

    Metal() {
        device = MTLCreateSystemDefaultDevice();
        if (device == nil) throw frames::Unavailable("no Metal device");
        target = std::string(device.name.UTF8String) + " (Metal)";
        queue = [device newCommandQueue];
        if (queue == nil) throw std::runtime_error("newCommandQueue failed");
    }

    id<MTLBuffer> buffer(const void* bytes, size_t n) {
        id<MTLBuffer> b = [device newBufferWithBytes:bytes length:n options:MTLResourceStorageModeShared];
        if (b == nil) throw std::runtime_error("newBufferWithBytes (" + to_string(n) + " bytes) failed");
        return b;
    }

    id<MTLBuffer> buffer(const frames::Bytes& bytes) { return buffer(bytes.data(), bytes.size()); }

    void load(const frames::Bytes& table_bytes, const std::vector<frames::Bytes>& programs) override {
        // set by any exception, its what() empty or not, so none is swallowed
        std::optional<std::string> failed;
        @autoreleasepool {
            try {
                tables = buffer(table_bytes);
                for (size_t i = 0; i < programs.size(); ++i) {
                    const std::string& entry = names.at(i);
                    const frames::Bytes& program = programs[i];
                    dispatch_data_t data =
                        dispatch_data_create(program.data(), program.size(), nullptr, DISPATCH_DATA_DESTRUCTOR_DEFAULT);
                    NSError* error = nil;
                    id<MTLLibrary> library = [device newLibraryWithData:data error:&error];
                    if (library == nil)
                        throw std::runtime_error("newLibraryWithData (" + entry + ") failed: " + describe(error));
                    id<MTLFunction> function =
                        [library newFunctionWithName:[NSString stringWithUTF8String:entry.c_str()]];
                    if (function == nil)
                        throw std::runtime_error("newFunctionWithName (" + entry +
                                                 "): no such function in the library");
                    id<MTLComputePipelineState> pipeline =
                        [device newComputePipelineStateWithFunction:function error:&error];
                    if (pipeline == nil)
                        throw std::runtime_error("newComputePipelineState (" + entry + ") failed: " + describe(error));
                    // the README's 64 per workgroup: a pipeline that cannot take them would fail at dispatch, or run
                    // fewer, far from the cause (the plan's P3)
                    if (pipeline.maxTotalThreadsPerThreadgroup < kWorkgroup)
                        throw std::runtime_error(entry + " allows " +
                                                 to_string(pipeline.maxTotalThreadsPerThreadgroup) +
                                                 " threads per threadgroup, not 64");
                    pipelines.push_back(pipeline);
                }
            } catch (const std::exception& e) {
                failed = e.what();
            }
        }
        if (failed) throw std::runtime_error(*failed);
    }

    std::vector<float> run(const frames::Request& r) override {
        const size_t out_bytes = size_t(r.n) * r.width * 4;
        std::vector<float> values(out_bytes / 4);
        // set by any exception, its what() empty or not, so none is swallowed
        std::optional<std::string> failed;
        @autoreleasepool {
            try {
                // every buffer before the encoder: an encoder released without endEncoding is Metal's own fault,
                // which would hide the failure that caused it
                id<MTLComputePipelineState> pipeline = pipelines.at(r.entry);
                id<MTLBuffer> params = buffer(r.params);
                std::vector<id<MTLBuffer>> axes;
                // binding 7's four lengths, in the MSL emitter's order: bindings 2, 3, 4 and 5
                uint32_t sizes[4] = {0, 0, 0, 0};
                for (size_t i = 0; i < r.axes.size(); ++i) {
                    axes.push_back(buffer(r.axes[i]));
                    sizes[i] = uint32_t(r.axes[i].size());
                }
                id<MTLBuffer> out = [device newBufferWithLength:out_bytes options:MTLResourceStorageModeShared];
                if (out == nil)
                    throw std::runtime_error("newBufferWithLength (" + to_string(out_bytes) + " bytes) failed");
                sizes[3] = uint32_t(out_bytes);
                id<MTLBuffer> grid = r.grid.empty() ? nil : buffer(r.grid);
                id<MTLBuffer> lengths = buffer(sizes, sizeof sizes);

                id<MTLCommandBuffer> cmd = [queue commandBuffer];
                if (cmd == nil) throw std::runtime_error("the command buffer could not be made");
                id<MTLComputeCommandEncoder> enc = [cmd computeCommandEncoder];
                if (enc == nil) throw std::runtime_error("the compute encoder could not be made");
                [enc setComputePipelineState:pipeline];
                [enc setBuffer:params offset:0 atIndex:0];
                [enc setBuffer:tables offset:0 atIndex:1];
                for (size_t i = 0; i < axes.size(); ++i) [enc setBuffer:axes[i] offset:0 atIndex:2 + i];
                [enc setBuffer:out offset:0 atIndex:5];
                if (grid != nil) [enc setBuffer:grid offset:0 atIndex:6];
                [enc setBuffer:lengths offset:0 atIndex:7];
                [enc dispatchThreadgroups:MTLSizeMake(r.gx, r.gy, 1)
                    threadsPerThreadgroup:MTLSizeMake(kWorkgroup, 1, 1)];
                [enc endEncoding];
                [cmd commit];
                [cmd waitUntilCompleted];
                // anything but completed would hand back output the device may not have written
                if (cmd.status != MTLCommandBufferStatusCompleted)
                    throw std::runtime_error("the command buffer failed: " + describe(cmd.error));
                std::memcpy(values.data(), out.contents, out_bytes);
            } catch (const std::exception& e) {
                failed = e.what();
            }
        }
        if (failed) throw std::runtime_error(*failed);
        return values;
    }
};

std::unique_ptr<frames::Backend> open_backend(const std::string& api) {
    if (api == "metal") return std::make_unique<Metal>();
    throw std::runtime_error("unknown --api " + api + ": metal");
}

}  // namespace

int main(int argc, char** argv) { return frames::serve(argc, argv, open_backend); }
