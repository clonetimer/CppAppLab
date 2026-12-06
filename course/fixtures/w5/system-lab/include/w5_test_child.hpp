#pragma once
#include <initializer_list>
#include <string>
#include <vector>
inline std::vector<std::string> w5_child(std::initializer_list<std::string> args) {
    std::vector<std::string> result{CPPAPPLAB_W5_CHILD};
    result.insert(result.end(), args.begin(), args.end());
    return result;
}
