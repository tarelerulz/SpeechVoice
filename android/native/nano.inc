#include "host_copy.h"
#include "noise_copy.h"
#include <algorithm>
#include <array>
#include <chrono>
#include <cmath>
#include <cstdio>
#include <cstring>
#include <deque>
#include <dlfcn.h>
#include <fstream>
#include <functional>
#include <future>
#include <iostream>
#include <malloc.h>
#include <map>
#include <memory>
#include <poll.h>
#include <sstream>
#include <string_view>
#include <sys/socket.h>
#include <sys/un.h>
#include <thread>
#include <unistd.h>
#include <unordered_map>

extern "C" {
int hn_cpu_decode(const float ** w, const float * x, int T, int a, int b, int threads, float * spec);
int hn_cpu_decode_complex(const float ** w, const float * x, int T, int threads, float * spec);
int hn_cpu2_decode(const float ** w, const float * x, int T, int threads, float * out, int cplx);
int hn_cpu2_decode_framed(const float ** w, const float * x, int T, int threads, float * framed_out);
int hn_cpu2_complex_from_cf(const float * cf, int T, int Tp, int threads, float * out);
int hn_cpu2_cf_to_framed(const float * cf, int T, int Tp, int threads, float * framed_out);
void hn_cpu2_set_engine(int mode, int mask);
void hn_cpu2_copy(float * dst, const float * src, size_t n, int threads);
void hn_front_init(const float ** dur_w, const float ** aco_w);
void hn_front_run(int is_acoustic, const int32_t * tok, const float * feats, int n, int threads, float * out);
void hn_ola_dc(const float * framed, int T, int threads, float * out);
void hn_float_to_pcm16(const float * src, size_t n, int16_t * dst, int threads);
void hn_finish_audio(const float * merged, size_t n_samp, int16_t * pcm_out,
                     float target_gain, int gate_on, double gate_db,
                     int lift_on, double cons_db, double hf_hz, double hf_share, int threads);
}


#include <stdexcept>
#include <cctype>
struct SanoTtsEncoded{std::vector<int32_t> token_ids;std::string dropped;};
using SanoTtsTooLongError=std::runtime_error;
namespace fast_fe {

constexpr int kEspeakPhonemesIpaTie = 0x02 | (0x01 << 7) | (0x0361 << 8);
constexpr std::string_view kTieDefault = "͡";
constexpr std::string_view kTieMisaki = "^";
constexpr std::string_view kSyllabic = "̩";
constexpr std::string_view kPunctuationMarks = "!'(),-.:;?\"";

static constexpr std::array<const char *, 59> kSymbols = {
    " ", "!", "\"", "(", ")", ",", ".", ":", ";",
    "?", "A", "I", "O", "T", "W", "Y", "b",
    "d", "f", "h", "i", "j", "k", "l", "m",
    "n", "p", "s", "t", "u", "v", "w", "z",
    "æ", "ð", "ŋ", "ɐ", "ɑ",
    "ɔ", "ə", "ɛ", "ɜ", "ɡ",
    "ɪ", "ɹ", "ʃ", "ʊ", "ʌ",
    "ʒ", "ʤ", "ʧ", "ˈ", "ˌ",
    "θ", "ᵊ", "ᵻ", "—", "“",
    "”",
};

static inline const char * symbol_for_id_fast(int32_t id) {
    if (id >= 3 && id < 62) return kSymbols[id - 3];
    return "";
}

static const std::unordered_map<std::string, int32_t> & vocabulary() {
    static const std::unordered_map<std::string, int32_t> table = [] {
        std::unordered_map<std::string, int32_t> out;
        int32_t id = 3;
        for (const char * s : kSymbols) out.emplace(s, id++);
        return out;
    }();
    return table;
}

static void replace_all(std::string & value, std::string_view from, std::string_view to) {
    if (from.empty()) return;
    size_t pos = 0;
    while ((pos = value.find(from, pos)) != std::string::npos) {
        value.replace(pos, from.size(), to);
        pos += to.size();
    }
}

static std::string apply_e2m(std::string ps) {
    static const std::array<std::pair<const char *, const char *>, 20> kE2M = {{
        {"ʔˌn̩", "ʔn"}, {"ʔn̩", "ʔn"},
        {"a^ɪ", "I"}, {"a^ʊ", "W"}, {"d^ʒ", "ʤ"},
        {"e^ɪ", "A"}, {"t^ʃ", "ʧ"}, {"ɔ^ɪ", "Y"},
        {"ə^l", "ᵊl"},
        {"ʲo", "jo"}, {"ʲə", "jə"}, {"e", "A"}, {"ʲ", ""},
        {"ɚ", "əɹ"}, {"r", "ɹ"}, {"x", "k"}, {"ç", "k"},
        {"ɐ", "ə"}, {"ɬ", "l"}, {"̃", ""},
    }};
    const auto not_space = [](unsigned char ch) { return std::isspace(ch) == 0; };
    ps.erase(ps.begin(), std::find_if(ps.begin(), ps.end(), not_space));
    ps.erase(std::find_if(ps.rbegin(), ps.rend(), not_space).base(), ps.end());
    for (const auto & [from, to] : kE2M) replace_all(ps, from, to);
    size_t at = 0;
    while ((at = ps.find(kSyllabic, at)) != std::string::npos) {
        size_t start = at;
        while (start > 0 && (static_cast<unsigned char>(ps[start - 1]) & 0xC0U) == 0x80U) --start;
        if (start == at || std::isspace(static_cast<unsigned char>(ps[start])) != 0) {
            ps.erase(at, kSyllabic.size()); continue;
        }
        ps.erase(at, kSyllabic.size());
        ps.insert(start, "ᵊ");
        at = start + std::strlen("ᵊ");
    }
    replace_all(ps, "o^ʊ", "O");
    replace_all(ps, "ɜːɹ", "ɜɹ");
    replace_all(ps, "ɜː", "ɜɹ");
    replace_all(ps, "ɪə", "iə");
    replace_all(ps, "ː", "");
    replace_all(ps, "o", "ɔ");
    replace_all(ps, "ɾ", "T");
    replace_all(ps, "ʔ", "t");
    replace_all(ps, "^", "");
    return ps;
}

static bool is_punct(char ch) { return kPunctuationMarks.find(ch) != std::string_view::npos; }
static bool is_space(char ch) { return std::isspace(static_cast<unsigned char>(ch)) != 0; }

struct MarkIndex { std::string mark; char position = 'I'; };

static std::pair<std::vector<std::string>, std::vector<MarkIndex>> preserve_punctuation(const std::string & line) {
    std::vector<std::pair<size_t, size_t>> runs;
    size_t i = 0;
    while (i < line.size()) {
        if (!is_space(line[i]) && !is_punct(line[i])) { ++i; continue; }
        size_t end = i; bool has_mark = false;
        while (end < line.size() && (is_space(line[end]) || is_punct(line[end]))) {
            has_mark = has_mark || is_punct(line[end]); ++end;
        }
        if (has_mark) runs.emplace_back(i, end);
        i = end;
    }
    if (runs.empty()) return {{line}, {}};
    if (runs.size() == 1 && runs[0].first == 0 && runs[0].second == line.size()) return {{}, {{line, 'A'}}};
    std::vector<MarkIndex> marks; marks.reserve(runs.size());
    for (size_t idx = 0; idx < runs.size(); ++idx) {
        char pos = 'I';
        if (idx == 0 && runs[idx].first == 0) pos = 'B';
        else if (idx + 1 == runs.size() && runs[idx].second == line.size()) pos = 'E';
        marks.push_back({line.substr(runs[idx].first, runs[idx].second - runs[idx].first), pos});
    }
    std::vector<std::string> chunks;
    std::string rest = line;
    for (const auto & mark : marks) {
        const size_t at = rest.find(mark.mark);
        if (at == std::string::npos) { chunks.push_back(rest); rest.clear(); continue; }
        chunks.push_back(rest.substr(0, at));
        rest.erase(0, at + mark.mark.size());
    }
    chunks.push_back(rest);
    chunks.erase(std::remove_if(chunks.begin(), chunks.end(), [](const std::string & s) { return s.empty(); }), chunks.end());
    return {std::move(chunks), std::move(marks)};
}

static std::string restore_punctuation(std::vector<std::string> chunk_phonemes, std::vector<MarkIndex> marks) {
    std::deque<std::string> text(chunk_phonemes.begin(), chunk_phonemes.end());
    std::deque<MarkIndex> pending(marks.begin(), marks.end());
    std::vector<std::string> out;
    size_t pos = 0;
    while (!text.empty() || !pending.empty()) {
        if (pending.empty()) {
            for (auto & line : text) {
                if (line.empty() || line.back() != ' ') line.push_back(' ');
                out.push_back(std::move(line));
            }
            text.clear();
        } else if (text.empty()) {
            std::string joined;
            for (const auto & mark : pending) joined += mark.mark;
            out.push_back(std::move(joined));
            pending.clear();
        } else if (pos == 0) {
            const auto cur = pending.front(); pending.pop_front();
            if (!text.front().empty() && text.front().back() == ' ') text.front().pop_back();
            const bool ends_sep = !cur.mark.empty() && cur.mark.back() == ' ';
            if (cur.position == 'B') text.front() = cur.mark + text.front();
            else if (cur.position == 'E') { out.push_back(text.front() + cur.mark + (ends_sep ? "" : " ")); text.pop_front(); ++pos; }
            else if (cur.position == 'A') { out.push_back(cur.mark + (ends_sep ? "" : " ")); ++pos; }
            else {
                if (text.size() == 1) text.front() += cur.mark;
                else { auto first = std::move(text.front()); text.pop_front(); text.front() = first + cur.mark + text.front(); }
            }
        } else {
            auto & line = text.front();
            if (line.empty() || line.back() != ' ') line.push_back(' ');
            out.push_back(std::move(line)); text.pop_front(); ++pos;
        }
    }
    std::string res; for (const auto & l : out) res += l;
    return res;
}

static std::string postprocess_espeak_line(std::string line) {
    const auto not_space = [](unsigned char ch) { return std::isspace(ch) == 0; };
    line.erase(line.begin(), std::find_if(line.begin(), line.end(), not_space));
    line.erase(std::find_if(line.rbegin(), line.rend(), not_space).base(), line.end());
    std::replace(line.begin(), line.end(), '\n', ' ');
    replace_all(line, "  ", " ");
    std::string squeezed; squeezed.reserve(line.size());
    for (char ch : line) { if (ch == '_' && !squeezed.empty() && squeezed.back() == '_') continue; squeezed.push_back(ch); }
    line = std::move(squeezed);
    replace_all(line, "_ ", " ");
    if (line.find('(') != std::string::npos) {
        std::string unflagged; size_t at = 0;
        while (at < line.size()) {
            if (line[at] == '(') { size_t close = line.find(')', at + 1); if (close != std::string::npos) { at = close + 1; continue; } }
            unflagged.push_back(line[at++]);
        }
        line = std::move(unflagged);
    }
    if (line.empty()) return line;
    std::string out; size_t start = 0;
    while (start <= line.size()) {
        size_t end = line.find(' ', start);
        if (end == std::string::npos) end = line.size();
        std::string word = line.substr(start, end - start);
        word.erase(std::remove(word.begin(), word.end(), '_'), word.end());
        out += word; out.push_back(' ');
        if (end == line.size()) break;
        start = end + 1;
    }
    return out;
}

static std::string rewrite_ties_per_word(const std::string & line_in) {
    std::string line = line_in;
    const auto not_space = [](unsigned char ch) { return std::isspace(ch) == 0; };
    line.erase(line.begin(), std::find_if(line.begin(), line.end(), not_space));
    line.erase(std::find_if(line.rbegin(), line.rend(), not_space).base(), line.end());
    std::replace(line.begin(), line.end(), '\n', ' ');
    replace_all(line, "  ", " ");
    if (line.empty()) return line;
    std::string out; size_t start = 0;
    while (start <= line.size()) {
        size_t end = line.find(' ', start);
        if (end == std::string::npos) end = line.size();
        std::string word = line.substr(start, end - start);
        replace_all(word, kTieDefault, kTieMisaki);
        out += word; out.push_back(' ');
        if (end == line.size()) break;
        start = end + 1;
    }
    return out;
}

struct FastFrontend {
    void * handle = nullptr;
    int (*init_fn)(int, int, const char *, int) = nullptr;
    int (*voice_fn)(const char *) = nullptr;
    const char * (*phon_fn)(const void **, int, int) = nullptr;
    int (*term_fn)() = nullptr;
    int64_t max_tokens = 207;
    bool ok = false;

    bool init(const std::string & lib, const std::string & data, int64_t mt = 207) {
        max_tokens = mt;
        handle = dlopen(lib.c_str(), RTLD_NOW);
        if (!handle) return false;
        init_fn  = (decltype(init_fn))dlsym(handle, "espeak_Initialize");
        voice_fn = (decltype(voice_fn))dlsym(handle, "espeak_SetVoiceByName");
        phon_fn  = (decltype(phon_fn))dlsym(handle, "espeak_TextToPhonemes");
        term_fn  = (decltype(term_fn))dlsym(handle, "espeak_Terminate");
        if (!init_fn || !voice_fn || !phon_fn || !term_fn) return false;
        std::string parent = data;
        while (parent.size() > 1 && parent.back() == '/') parent.pop_back();
        size_t sl = parent.rfind('/');
        parent = (sl != std::string::npos) ? parent.substr(0, sl) : "";
        if (init_fn(2, 0, parent.empty() ? nullptr : parent.c_str(), 0x8000) <= 0) return false;
        if (voice_fn("en-us") != 0) return false;
        ok = true;
        return true;
    }

    ~FastFrontend() {
        if (ok && term_fn) term_fn();
        if (handle) dlclose(handle);
    }

    std::string phonemize_raw(const std::string & text) const {
        std::string out;
        const void * cursor = text.c_str();
        while (cursor && *static_cast<const char *>(cursor)) {
            const void * prev = cursor;
            const char * clause = phon_fn(&cursor, 1, kEspeakPhonemesIpaTie);
            if (!clause) break;
            if (!out.empty()) out += " ";
            out += clause;
            if (cursor == prev) throw std::runtime_error("eSpeak-ng did not advance cursor");
        }
        return out;
    }

    SanoTtsEncoded encode(const std::string & text) const {
        auto [chunks, marks] = preserve_punctuation(text);
        std::vector<std::string> chunk_phonemes;
        chunk_phonemes.reserve(chunks.size());
        for (const auto & ch : chunks) chunk_phonemes.push_back(postprocess_espeak_line(phonemize_raw(ch)));
        const std::string restored = restore_punctuation(std::move(chunk_phonemes), std::move(marks));
        std::string ipa = apply_e2m(rewrite_ties_per_word(restored));

        const auto & vocab = vocabulary();
        SanoTtsEncoded out;
        out.token_ids.reserve(ipa.size() + 2);
        out.token_ids.push_back(1);
        for (size_t i = 0; i < ipa.size();) {
            size_t len = 1;
            const auto lead = static_cast<unsigned char>(ipa[i]);
            if ((lead & 0xF8U) == 0xF0U) len = 4;
            else if ((lead & 0xF0U) == 0xE0U) len = 3;
            else if ((lead & 0xE0U) == 0xC0U) len = 2;
            len = std::min(len, ipa.size() - i);
            const auto found = vocab.find(ipa.substr(i, len));
            if (found != vocab.end()) out.token_ids.push_back(found->second);
            else out.dropped.append(ipa, i, len);
            i += len;
        }
        if (out.token_ids.size() == 1)
            throw std::runtime_error("sanoTTS phonemization produced no symbols in the packaged vocabulary");
        out.token_ids.push_back(2);
        if (static_cast<int64_t>(out.token_ids.size()) > max_tokens)
            throw SanoTtsTooLongError("sanoTTS phoneme sequence too long");
        return out;
    }
};

}  // namespace fast_fe

struct Tensor { std::vector<float> v; std::vector<int64_t> shape; };
static std::map<std::string, Tensor> W;
static const float * w(const std::string & n) {
    auto it = W.find(n);
    if (it == W.end()) throw std::runtime_error("missing tensor " + n);
    return it->second.v.data();
}

static void init_neon_front() {
    std::vector<const float *> dw, aw;
    dw.push_back(w("duration.embedding.weight"));
    dw.push_back(w("duration.input_proj.weight"));
    dw.push_back(w("duration.input_proj.bias"));
    for (int i = 0; i < 3; i++) {
        std::string q = "duration.blocks." + std::to_string(i);
        for (auto s : {".net.0.weight", ".net.0.bias", ".net.2.weight", ".net.2.bias", ".scale"}) dw.push_back(w(q + s));
    }
    dw.push_back(w("duration.output.weight"));
    dw.push_back(w("duration.output.bias"));

    aw.push_back(w("acoustic.embedding.weight"));
    aw.push_back(w("acoustic.token_input_proj.weight"));
    aw.push_back(w("acoustic.token_input_proj.bias"));
    for (int i = 0; i < 3; i++) {
        std::string q = "acoustic.token_blocks." + std::to_string(i);
        for (auto s : {".net.0.weight", ".net.0.bias", ".net.2.weight", ".net.2.bias", ".scale"}) aw.push_back(w(q + s));
    }
    hn_front_init(dw.data(), aw.data());
}

static void merged_embed() {
    const float * E = w("decoder.embed.weight");
    const float * Wo = w("acoustic.output.weight");
    const float * bo = w("acoustic.output.bias");
    const float * N = w("decoder.noise_adapter.weight");
    Tensor f; f.shape = {62, 36, 7}; f.v.assign(62 * 36 * 7, 0.0f);
    for (int o = 0; o < 62; o++)
        for (int k = 0; k < 7; k++) {
            for (int c = 0; c < 31; c++) {
                double s = 0;
                for (int m = 0; m < 100; m++) s += (double)E[(o * 100 + m) * 7 + k] * Wo[m * 31 + c];
                f.v[(o * 36 + c) * 7 + k] = (float)s;
            }
            double s = 0;
            for (int m = 0; m < 100; m++) s += (double)E[(o * 100 + m) * 7 + k] * bo[m];
            f.v[(o * 36 + 31) * 7 + k] = (float)s;
            for (int c = 0; c < 4; c++) f.v[(o * 36 + 32 + c) * 7 + k] = N[(o * 4 + c) * 7 + k];
        }
    Tensor b; b.shape = {62}; b.v.resize(62);
    for (int o = 0; o < 62; o++) b.v[o] = (float)((double)w("decoder.embed.bias")[o] + w("decoder.noise_adapter.bias")[o]);
    W["fused.embed.weight"] = std::move(f);
    W["fused.embed.bias"] = std::move(b);
}

static std::vector<const float *> decoder_order() {
    std::vector<std::string> n = {"acoustic.frame_input_proj.weight", "acoustic.frame_input_proj.bias"};
    for (int i = 0; i < 3; i++) {
        std::string q = "acoustic.frame_blocks." + std::to_string(i);
        for (auto s : {".net.0.weight", ".net.0.bias", ".net.2.weight", ".net.2.bias", ".scale"}) n.push_back(q + s);
    }
    for (auto s : {"fused.embed.weight", "fused.embed.bias", "decoder.norm.weight", "decoder.norm.bias"}) n.push_back(s);
    for (int i = 0; i < 4; i++) {
        std::string q = "decoder.blocks." + std::to_string(i);
        for (auto s : {".dwconv.weight", ".dwconv.bias", ".norm.weight", ".norm.bias", ".pwconv1.weight", ".pwconv1.bias",
                       ".pwconv2.weight", ".pwconv2.bias", ".gamma"}) n.push_back(q + s);
    }
    for (auto s : {"decoder.final_norm.weight", "decoder.final_norm.bias", "decoder.head.weight", "decoder.head.bias"}) n.push_back(s);
    std::vector<const float *> p;
    for (auto & s : n) p.push_back(w(s));
    return p;
}
static std::map<std::string, double> timing;

static std::vector<float> synth(const std::vector<int32_t> & tok, uint64_t seed, int threads, std::vector<int64_t> & d) {
    using clk = std::chrono::steady_clock;
    auto t0 = clk::now();
    auto ms = [](clk::time_point a) { return std::chrono::duration<double, std::milli>(clk::now() - a).count(); };
    const int64_t n = (int64_t)tok.size(), max_tokens = 207, max_frames = 80;
    auto dur_feats = hn::duration_features(n, max_tokens);
    std::vector<float> logd((size_t)n);
    hn_front_run(0, tok.data(), dur_feats.data(), (int)n, threads, logd.data());
    int64_t T = 0;
    d = hn::round_durations(logd, 1.0, max_frames, max_tokens * max_frames, T);
    if (T < 2) throw std::runtime_error("too few frames");
    auto tok_feats = hn::token_features(n, d);
    std::vector<float> ctx((size_t)31 * n);
    hn_front_run(1, tok.data(), tok_feats.data(), (int)n, threads, ctx.data());
    auto expanded = hn::expand_context(ctx, d, 31, n, T);
    auto ff = hn::frame_features(n, d, T);
    auto noise = hn::seeded_noise(seed, 4, T);
    std::vector<float> x((size_t)40 * T, 0.0f);
    std::copy(expanded.begin(), expanded.end(), x.begin());
    std::copy(ff.begin(), ff.end(), x.begin() + 31 * T);
    std::fill_n(x.begin() + 34 * T, T, 1.0f);
    std::copy(noise.begin(), noise.end(), x.begin() + 35 * T);
    timing["front"] += ms(t0);

    t0 = clk::now();
    static auto order = decoder_order();

    std::vector<float> framed((size_t)T*1024);
    hn_cpu2_decode_framed(order.data(),x.data(),(int)T,threads,framed.data());
    timing["decoder"] += ms(t0);
    t0 = clk::now();
    std::vector<float> s((size_t)(T - 1) * 256);
    hn_ola_dc(framed.data(), (int)T, threads, s.data());
    timing["istft"] += ms(t0);
    return s;
}
