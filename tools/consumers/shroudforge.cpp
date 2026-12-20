// Compare profiles read by Kiln with ShroudForge's selection from its own archive.
#include "loaded-resources/select_resource_profile.h"
#include <iostream>
#include <stdexcept>
#include <string>
#include <vector>

using nlohmann::json;
using ResourceImplementation::select_resource_profile;

int main() {
    try {
        json input;
        std::cin >> input;
        const auto profiles = input.at("catalog").get<std::vector<json>>();
        size_t checked = 0;
        for (const auto& row : input.at("kiln")) {
            const auto& expected = row.at("profile");
            auto image = expected.at("image");
            image["target"] = expected.at("target");
            const auto selected = select_resource_profile(image, 4, profiles);
            const auto id = expected.at("id").get<std::string>();
            if (!selected.error.empty() || selected.diagnostics.at("exactMatches") != 1 ||
                selected.diagnostics.at("source") != "installed" || selected.profile.at("id") != id) {
                throw std::runtime_error(id + ": selection failed " + selected.error);
            }
            auto wrong = image;
            wrong["target"] = row.at("side") == "client" ? "enshrouded_server.exe" : "enshrouded.exe";
            if (select_resource_profile(wrong, 4, profiles).error.empty() ||
                select_resource_profile(image, 3, profiles).error.empty()) {
                throw std::runtime_error(id + ": wrong role or format accepted");
            }
            std::cout << id << "  " << image.at("sha256").get<std::string>() << "  both readers agree\n";
            ++checked;
        }
        if (checked == 0) throw std::runtime_error("no shared builds");
        std::cout << "Checked " << checked << " shared builds. No game process was started.\n";
    } catch (const std::exception& error) {
        std::cerr << error.what() << '\n';
        return 1;
    }
}
