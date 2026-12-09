#include "../../src/arkrogue/player/native/control_wire.h"
#include "../../src/arkrogue/player/native/protocol.h"
#include "contract_examples.h"
#include "../../src/arkrogue/player/native/control_receipt.h"
#include <iostream>

int main() {
    for (const auto& sample : ContractExamples) {
        ark::ControlRequest request;
        if (ark::ParseControlRequest(sample.wire, request) != sample.valid) {
            std::cerr << "Request parse mismatch: " << sample.wire << '\n';
            return 1;
        }
    }
    for (int value = 0; value <= 10; ++value) {
        if (ark::PlayerStateName(static_cast<ark::BattleStartupState>(value)) == "Unknown") return 2;
    }
    ark::ControlRequest request{"end", 1, 3, {}};
    if (ark::CheckControlIdentity(request, 2, 3) != "stale_session") return 3;
    if (ark::CheckControlIdentity(request, 1, 4) != "invalid_sequence") return 4;
    if (!ark::CheckControlIdentity(request, 1, 3).empty()) return 5;
    using namespace ark::control_receipt;
    if (!VerifiedOpening(0, 0, true) || VerifiedOpening(0, 0, false) || VerifiedOpening(1, 1, true) ||
            VerifiedOpening({}, 0, true) || VerifiedOpening(0, {}, true) || VerifiedOpening(0, 1, true)) return 6;
    if (ForwardFrame(0, 2) != 2u || ForwardFrame(0, 0) || ForwardFrame(0, 18001) ||
            ForwardFrame(4294967295u, 1)) return 7;
    if (!ReachedExact(0, 0) || ReachedExact(120, 121) || ReachedExact({}, 0) || ReachedExact(0, {})) return 8;
    Journal journal;
    const std::string key(32, 'a');
    if (!ValidId(key) || ValidId("short") || ValidId(std::string(32, 'z'))) return 9;
    if (!journal.Sync(4)) return 10;
    journal.rows[key].Update("queued", "not_consumed");
    if (!journal.Find(key) || journal.Find(key)->effect || journal.Sync(4)) return 11;
    if (!journal.Sync(5) || journal.Find(key)) return 12;
    std::cout << "Native Player contract: OK\n";
}
