#include <chrono>
#include <iostream>
#include <string>
#include <thread>
#include <io.h>
#include <fcntl.h>

int main(int argc, char** argv) {
    if (argc != 3) return 2;
    _setmode(_fileno(stdout), _O_BINARY);
    _setmode(_fileno(stderr), _O_BINARY);
    const std::string mode(argv[1]), value(argv[2]);
    if (mode == "stdout") std::cout << value << '\n';
    else if (mode == "stderr") std::cerr << value << '\n';
    else if (mode == "literal") std::cout << value;
    else if (mode == "exit") return std::stoi(value);
    else if (mode == "sleep") std::this_thread::sleep_for(std::chrono::milliseconds(std::stoi(value)));
    else if (mode == "output") std::cout << std::string(static_cast<std::size_t>(std::stoi(value)), 'x');
    else return 2;
    return 0;
}
