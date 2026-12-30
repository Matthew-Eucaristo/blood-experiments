CXX ?= g++
CXXFLAGS ?= -O3 -DNDEBUG -std=c++17 -pthread -Wall -Wextra

brt: brt.cpp
	$(CXX) $(CXXFLAGS) -o brt brt.cpp

clean:
	rm -f brt
