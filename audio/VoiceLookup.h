// SPDX-License-Identifier: GPL-2.0-or-later
#pragma once

#include <cstdint>
#include <cstdio>
#include <string>
#include <vector>

namespace voice_lookup {
using std::string;

/*
 *  Return a stable key for finite addsv variants. The generator hashes the
 *  same UTF-8 text after stripping the outer Chinese quote marks.
 */
inline string variant_suffix(const char* text) {
	string value = text ? text : "";
	while (!value.empty() && (value.front() == ' ' || value.front() == '\t'
							 || value.front() == '\r' || value.front() == '\n')) {
		value.erase(value.begin());
	}
	while (!value.empty() && (value.back() == ' ' || value.back() == '\t'
							 || value.back() == '\r' || value.back() == '\n')) {
		value.pop_back();
	}
	static const string open_quote  = "\xE3\x80\x8C";
	static const string close_quote = "\xE3\x80\x8D";
	while (value.size() >= open_quote.size() + close_quote.size()
		   && value.compare(0, open_quote.size(), open_quote) == 0
		   && value.compare(value.size() - close_quote.size(), close_quote.size(), close_quote) == 0) {
		value.erase(value.size() - close_quote.size());
		value.erase(0, open_quote.size());
	}
	std::uint32_t hash = 2166136261u;
	for (unsigned char c : value) {
		hash = (hash ^ c) * 16777619u;
	}
	char suffix[16];
	std::snprintf(suffix, sizeof(suffix), "_v%08x", hash);
	return suffix;
}

// Use identical keys for the archive and loose files. Prefer an exact
// text variant to a recording of another line at the same offset.
inline std::vector<string> candidates(const string& base, const char* text, int speaker, int caller,
                                      const string& avatar_suffix) {
	const auto magnitude = [](int id) { return id < 0 ? 0u - unsigned(id) : unsigned(id); };
	const auto npc = magnitude(speaker);
	const auto source = magnitude(caller);
	const bool avatar = npc == 356 || (!npc && !source);
	std::vector<string> keys;
	for (const auto& prefix : {base + variant_suffix(text), base}) {
		if (avatar) {
			keys.push_back(prefix + avatar_suffix);
		}
		if (npc) {
			keys.push_back(prefix + "_npc" + std::to_string(npc));
		}
		if (!avatar && source && source != npc) {
			keys.push_back(prefix + "_npc" + std::to_string(source));
		}
		keys.push_back(prefix);
	}
	return keys;
}
}    // namespace voice_lookup
