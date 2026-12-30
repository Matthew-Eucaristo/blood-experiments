// Tiny RFC 4180 scan+aggregate kernel for language comparison (not a SQL engine).
// Usage: bcsv-kernel count FILE
//        bcsv-kernel sum FILE COLINDEX
#include <cstdint>
#include <cstdio>
#include <fstream>
#include <iostream>
#include <string>
#include <vector>

static bool next_record(const std::string& buf, size_t& i, std::vector<std::string>& fields) {
    fields.clear();
    if (i >= buf.size()) return false;
    while (i < buf.size()) {
        if (buf[i] == '"') {
            ++i;
            std::string f;
            while (i < buf.size()) {
                if (buf[i] == '"') {
                    if (i + 1 < buf.size() && buf[i + 1] == '"') {
                        f.push_back('"');
                        i += 2;
                        continue;
                    }
                    ++i;
                    break;
                }
                f.push_back(buf[i++]);
            }
            fields.push_back(std::move(f));
        } else {
            size_t start = i;
            while (i < buf.size() && buf[i] != ',' && buf[i] != '\n' && buf[i] != '\r') ++i;
            fields.emplace_back(buf.data() + start, i - start);
        }
        if (i >= buf.size()) break;
        if (buf[i] == ',') {
            ++i;
            continue;
        }
        if (buf[i] == '\r') ++i;
        if (i < buf.size() && buf[i] == '\n') ++i;
        break;
    }
    return true;
}

int main(int argc, char** argv) {
    if (argc < 3) {
        std::cerr << "usage: bcsv-kernel count|sum FILE [col]\n";
        return 2;
    }
    std::ifstream in(argv[2], std::ios::binary);
    std::string buf((std::istreambuf_iterator<char>(in)), std::istreambuf_iterator<char>());
    size_t i = 0;
    std::vector<std::string> fields;
    if (!next_record(buf, i, fields)) return 1;  // header
    std::string mode = argv[1];
    if (mode == "count") {
        uint64_t n = 0;
        while (next_record(buf, i, fields)) ++n;
        std::cout << "c\n" << n << "\n";
    } else if (mode == "sum") {
        int col = std::stoi(argv[3]);
        int64_t s = 0;
        while (next_record(buf, i, fields)) {
            if (col < (int)fields.size()) s += std::strtoll(fields[col].c_str(), nullptr, 10);
        }
        std::cout << "s\n" << s << "\n";
    } else {
        return 2;
    }
    return 0;
}
