CXX ?= clang++
CXXFLAGS ?= -O3 -DNDEBUG -std=c++17 -pthread -Wall -Wextra -march=native

engine: engine.cpp
	$(CXX) $(CXXFLAGS) -o engine engine.cpp

clean:
	rm -f engine
