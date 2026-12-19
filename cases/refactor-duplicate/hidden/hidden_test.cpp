// Hidden acceptance tests for level 1. Never shown to the pipeline.
#include <iostream>
#include <string>
#include "greeting.h"

int main() {
    int failures = 0;
    auto expect = [&](const std::string& got, const std::string& want) {
        if (got != want) {
            std::cerr << "expected \"" << want << "\", got \"" << got << "\"\n";
            ++failures;
        }
    };
    expect(greeting("Jenkins", "Hi"), "Hi, Jenkins!");
    expect(greeting("Ada", "Good morning"), "Good morning, Ada!");
    expect(greeting("Jenkins"), "Hello, Jenkins!");
    expect(greeting(""), "Hello, world!");
    expect(greeting("", "Hi"), "Hi, world!");
    return failures == 0 ? 0 : 1;
}
