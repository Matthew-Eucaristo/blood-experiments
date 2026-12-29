// C++ peer of blood-raytracer. Same algorithm, scene file, RNG, BVH, and
// float64 path as the Blood original. Idiomatic C++17, -O3, no hand SIMD.
#include <algorithm>
#include <chrono>
#include <cmath>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <fstream>
#include <iostream>
#include <sstream>
#include <string>
#include <thread>
#include <utility>
#include <vector>

namespace brt {
constexpr double PI = 3.14159265358979323846;
constexpr double TMIN = 1e-4;
constexpr double INF = 1e30;

struct Vec3 {
    double x = 0, y = 0, z = 0;
    Vec3 operator+(Vec3 b) const { return {x + b.x, y + b.y, z + b.z}; }
    Vec3 operator-(Vec3 b) const { return {x - b.x, y - b.y, z - b.z}; }
    Vec3 operator-() const { return {-x, -y, -z}; }
    Vec3 operator*(Vec3 b) const { return {x * b.x, y * b.y, z * b.z}; }
    Vec3 operator*(double s) const { return {x * s, y * s, z * s}; }
    Vec3 operator/(double s) const { return {x / s, y / s, z / s}; }
};

inline Vec3 operator*(double s, Vec3 a) { return a * s; }
inline double dot(Vec3 a, Vec3 b) { return a.x * b.x + a.y * b.y + a.z * b.z; }
inline Vec3 cross(Vec3 a, Vec3 b) {
    return {a.y * b.z - a.z * b.y, a.z * b.x - a.x * b.z, a.x * b.y - a.y * b.x};
}
inline double len2(Vec3 a) { return dot(a, a); }
inline double len(Vec3 a) { return std::sqrt(len2(a)); }
inline Vec3 unit(Vec3 a) {
    double n = len(a);
    return n > 0 ? a / n : Vec3{};
}
inline Vec3 lerp(Vec3 a, Vec3 b, double t) { return a * (1 - t) + b * t; }
inline Vec3 reflect(Vec3 v, Vec3 n) { return v - n * (2 * dot(v, n)); }
inline double clamp01(double x) { return x < 0 ? 0 : (x > 1 ? 1 : x); }
inline double fmin3(double a, double b) { return a < b ? a : b; }
inline double fmax3(double a, double b) { return a > b ? a : b; }

struct Ray {
    Vec3 o, d;
    Vec3 at(double t) const { return o + d * t; }
};

// SplitMix64 mix then xorshift64*. Per-sample seed is independent of thread count.
struct Rng {
    uint64_t s;
    uint64_t next_u64() {
        uint64_t x = s;
        x ^= x >> 12;
        x ^= x << 25;
        x ^= x >> 27;
        s = x;
        return x * 0x2545F4914F6CDD1Dull;
    }
    double next() {
        return double(next_u64() >> 11) * (1.0 / 9007199254740992.0);
    }
};

inline uint64_t splitmix64(uint64_t z) {
    z = (z + 0x9E3779B97F4A7C15ull);
    z = (z ^ (z >> 30)) * 0xBF58476D1CE4E5B9ull;
    z = (z ^ (z >> 27)) * 0x94D049BB133111EBull;
    return z ^ (z >> 31);
}

inline Rng seed_pixel(uint64_t scene_seed, uint32_t x, uint32_t y, uint32_t sample) {
    uint64_t z = scene_seed;
    z ^= uint64_t(x) * 0x9E3779B97F4A7C15ull;
    z ^= uint64_t(y) * 0xC2B2AE3D27D4EB4Full;
    z ^= uint64_t(sample) * 0x165667B19E3779F9ull;
    uint64_t s = splitmix64(z);
    if (s == 0) s = 0x9E3779B97F4A7C15ull;
    return Rng{s};
}

inline Vec3 random_unit(Rng& rng) {
    double z = rng.next() * 2.0 - 1.0;
    double a = rng.next() * (2.0 * PI);
    double r = std::sqrt(std::max(0.0, 1.0 - z * z));
    return {r * std::cos(a), r * std::sin(a), z};
}

inline Vec3 random_in_disk(Rng& rng) {
    double r = std::sqrt(rng.next());
    double a = rng.next() * (2.0 * PI);
    return {r * std::cos(a), r * std::sin(a), 0};
}

inline Vec3 cosine_dir(Vec3 n, Rng& rng) {
    double r1 = rng.next();
    double r2 = rng.next();
    double phi = 2.0 * PI * r1;
    double x = std::cos(phi) * std::sqrt(r2);
    double y = std::sin(phi) * std::sqrt(r2);
    double z = std::sqrt(std::max(0.0, 1.0 - r2));
    Vec3 w = unit(n);
    Vec3 helper = std::fabs(w.x) > 0.9 ? Vec3{0, 1, 0} : Vec3{1, 0, 0};
    Vec3 v = unit(cross(w, helper));
    Vec3 u = cross(v, w);
    return unit(u * x + v * y + w * z);
}

enum MatKind { MAT_LAMBERT, MAT_METAL, MAT_GLASS, MAT_LIGHT, MAT_CHECKER };

struct Mat {
    MatKind kind = MAT_LAMBERT;
    Vec3 a{}, b{};
    double p = 0;
};

enum PrimKind { PRIM_SPHERE, PRIM_QUAD };

struct Prim {
    PrimKind kind = PRIM_SPHERE;
    Vec3 a{}, b{}, c{};
    Mat mat{};
};

struct Aabb {
    Vec3 mn{INF, INF, INF}, mx{-INF, -INF, -INF};
    void expand_pt(Vec3 p) {
        mn = {fmin3(mn.x, p.x), fmin3(mn.y, p.y), fmin3(mn.z, p.z)};
        mx = {fmax3(mx.x, p.x), fmax3(mx.y, p.y), fmax3(mx.z, p.z)};
    }
    void expand(const Aabb& o) {
        expand_pt(o.mn);
        expand_pt(o.mx);
    }
    Vec3 centroid() const { return (mn + mx) * 0.5; }
};

inline Aabb prim_bounds(const Prim& p) {
    Aabb b;
    if (p.kind == PRIM_SPHERE) {
        Vec3 r{p.b.x, p.b.x, p.b.x};
        b.expand_pt(p.a - r);
        b.expand_pt(p.a + r);
    } else {
        Vec3 q = p.a, u = p.b, v = p.c;
        b.expand_pt(q);
        b.expand_pt(q + u);
        b.expand_pt(q + v);
        b.expand_pt(q + u + v);
    }
    const double pad = 1e-4;
    if (b.mx.x - b.mn.x < pad) {
        b.mn.x -= pad;
        b.mx.x += pad;
    }
    if (b.mx.y - b.mn.y < pad) {
        b.mn.y -= pad;
        b.mx.y += pad;
    }
    if (b.mx.z - b.mn.z < pad) {
        b.mn.z -= pad;
        b.mx.z += pad;
    }
    return b;
}

inline bool aabb_hit(const Aabb& b, const Ray& r, double tmin, double tmax) {
    for (int a = 0; a < 3; a++) {
        double orig = a == 0 ? r.o.x : (a == 1 ? r.o.y : r.o.z);
        double dir = a == 0 ? r.d.x : (a == 1 ? r.d.y : r.d.z);
        double mn = a == 0 ? b.mn.x : (a == 1 ? b.mn.y : b.mn.z);
        double mx = a == 0 ? b.mx.x : (a == 1 ? b.mx.y : b.mx.z);
        double inv = 1.0 / dir;
        double t0 = (mn - orig) * inv;
        double t1 = (mx - orig) * inv;
        if (inv < 0) std::swap(t0, t1);
        tmin = t0 > tmin ? t0 : tmin;
        tmax = t1 < tmax ? t1 : tmax;
        if (tmax <= tmin) return false;
    }
    return true;
}

struct Hit {
    double t = 0;
    Vec3 p{}, n{};
    bool front = true;
    Mat mat{};
};

inline bool sphere_hit(const Prim& p, const Ray& r, double tmin, double tmax, Hit& h) {
    Vec3 oc = r.o - p.a;
    double a = len2(r.d);
    double half_b = dot(oc, r.d);
    double c = len2(oc) - p.b.x * p.b.x;
    double disc = half_b * half_b - a * c;
    if (disc < 0) return false;
    double s = std::sqrt(disc);
    double t = (-half_b - s) / a;
    if (t < tmin || t > tmax) {
        t = (-half_b + s) / a;
        if (t < tmin || t > tmax) return false;
    }
    h.t = t;
    h.p = r.at(t);
    Vec3 outward = (h.p - p.a) / p.b.x;
    h.front = dot(r.d, outward) < 0;
    h.n = h.front ? outward : -outward;
    h.mat = p.mat;
    return true;
}

inline bool quad_hit(const Prim& p, const Ray& r, double tmin, double tmax, Hit& h) {
    Vec3 q = p.a, u = p.b, v = p.c;
    Vec3 n = cross(u, v);
    double n2 = len2(n);
    if (n2 == 0) return false;
    double denom = dot(n, r.d);
    if (denom == 0) return false;
    double t = dot(n, q - r.o) / denom;
    if (t < tmin || t > tmax) return false;
    Vec3 w = r.at(t) - q;
    double d00 = dot(u, u), d01 = dot(u, v), d11 = dot(v, v);
    double d20 = dot(w, u), d21 = dot(w, v);
    double inv = 1.0 / (d00 * d11 - d01 * d01);
    double a = (d11 * d20 - d01 * d21) * inv;
    double b = (d00 * d21 - d01 * d20) * inv;
    if (a < 0 || b < 0 || a > 1 || b > 1) return false;
    h.t = t;
    h.p = r.at(t);
    Vec3 outward = unit(n);
    h.front = dot(r.d, outward) < 0;
    h.n = h.front ? outward : -outward;
    h.mat = p.mat;
    return true;
}

inline bool prim_hit(const Prim& p, const Ray& r, double tmin, double tmax, Hit& h) {
    return p.kind == PRIM_SPHERE ? sphere_hit(p, r, tmin, tmax, h) : quad_hit(p, r, tmin, tmax, h);
}

struct BvhNode {
    Aabb box;
    uint32_t left = 0, right = 0;
    uint32_t start = 0, count = 0;
};

struct Scene {
    std::vector<Prim> prims;
    std::vector<uint32_t> order;
    std::vector<BvhNode> nodes;
    std::vector<uint32_t> lights;
    Vec3 zenith{0, 0, 0}, horizon{0, 0, 0};
    Vec3 lookfrom{}, lookat{}, vup{0, 1, 0};
    double vfov = 40, aperture = 0, focus = 0, exposure = 1;
    uint32_t width = 400, height = 225, spp = 8, max_depth = 8;
    uint64_t seed = 1;
};

inline uint32_t bvh_build(Scene& sc, uint32_t lo, uint32_t hi) {
    BvhNode node;
    Aabb box, cb;
    for (uint32_t i = lo; i < hi; i++) {
        Aabb pb = prim_bounds(sc.prims[sc.order[i]]);
        box.expand(pb);
        cb.expand_pt(pb.centroid());
    }
    node.box = box;
    uint32_t n = hi - lo;
    uint32_t id = (uint32_t)sc.nodes.size();
    sc.nodes.push_back(node);
    if (n <= 2) {
        sc.nodes[id].start = lo;
        sc.nodes[id].count = n;
        return id;
    }
    int axis = 0;
    Vec3 ext = cb.mx - cb.mn;
    if (ext.y > ext.x && ext.y >= ext.z) axis = 1;
    else if (ext.z > ext.x && ext.z >= ext.y) axis = 2;
    std::sort(sc.order.begin() + lo, sc.order.begin() + hi, [&](uint32_t ia, uint32_t ib) {
        Vec3 ca = prim_bounds(sc.prims[ia]).centroid();
        Vec3 cb2 = prim_bounds(sc.prims[ib]).centroid();
        double a = axis == 0 ? ca.x : (axis == 1 ? ca.y : ca.z);
        double b = axis == 0 ? cb2.x : (axis == 1 ? cb2.y : cb2.z);
        if (a < b) return true;
        if (a > b) return false;
        return ia < ib;
    });
    uint32_t mid = lo + n / 2;
    uint32_t L = bvh_build(sc, lo, mid);
    uint32_t R = bvh_build(sc, mid, hi);
    sc.nodes[id].left = L;
    sc.nodes[id].right = R;
    sc.nodes[id].count = 0;
    return id;
}

inline void build_bvh(Scene& sc) {
    sc.order.resize(sc.prims.size());
    sc.lights.clear();
    for (uint32_t i = 0; i < sc.prims.size(); i++) {
        sc.order[i] = i;
        if (sc.prims[i].mat.kind == MAT_LIGHT && sc.prims[i].kind == PRIM_QUAD) sc.lights.push_back(i);
    }
    sc.nodes.clear();
    if (!sc.prims.empty()) bvh_build(sc, 0, (uint32_t)sc.prims.size());
}

inline bool bvh_hit(const Scene& sc, const Ray& r, double tmin, double tmax, Hit& h) {
    if (sc.nodes.empty()) return false;
    bool hit = false;
    uint32_t stack[64];
    int sp = 0;
    stack[sp++] = 0;
    while (sp) {
        const BvhNode& node = sc.nodes[stack[--sp]];
        if (!aabb_hit(node.box, r, tmin, tmax)) continue;
        if (node.count > 0) {
            for (uint32_t i = 0; i < node.count; i++) {
                Hit tmp;
                if (prim_hit(sc.prims[sc.order[node.start + i]], r, tmin, tmax, tmp)) {
                    hit = true;
                    tmax = tmp.t;
                    h = tmp;
                }
            }
        } else {
            if (sp < 62) {
                stack[sp++] = node.left;
                stack[sp++] = node.right;
            }
        }
    }
    return hit;
}

inline Vec3 albedo_at(const Hit& h) {
    if (h.mat.kind != MAT_CHECKER) return h.mat.a;
    double s = h.mat.p;
    long ix = (long)std::floor(h.p.x * s);
    long iz = (long)std::floor(h.p.z * s);
    return ((ix + iz) & 1) == 0 ? h.mat.a : h.mat.b;
}

inline Vec3 refract(Vec3 uv, Vec3 n, double eta) {
    double cos_theta = fmin3(dot(-uv, n), 1.0);
    Vec3 perp = (uv + n * cos_theta) * eta;
    Vec3 para = n * (-std::sqrt(std::fabs(1.0 - len2(perp))));
    return perp + para;
}

inline double schlick(double cos_theta, double eta) {
    double r0 = (1 - eta) / (1 + eta);
    r0 *= r0;
    double x = 1 - cos_theta;
    double x2 = x * x;
    return r0 + (1 - r0) * x2 * x2 * x;
}

struct Trace {
    Vec3 color;
    uint64_t rays;
};

inline Vec3 sky_color(const Scene& sc, Vec3 d) {
    if (sc.zenith.x == 0 && sc.zenith.y == 0 && sc.zenith.z == 0 &&
        sc.horizon.x == 0 && sc.horizon.y == 0 && sc.horizon.z == 0) {
        return {};
    }
    Vec3 u = unit(d);
    double t = 0.5 * (u.y + 1.0);
    return lerp(sc.horizon, sc.zenith, t);
}

// Direct lighting for Lambert/checker. Quad lights only. Specular bounces
// still collect emission on hit so mirrors and glass see lamps.
inline Vec3 sample_lights(const Scene& sc, const Hit& h, Vec3 n, Vec3 alb, Rng& rng, uint64_t& rays) {
    if (sc.lights.empty()) return {};
    double u_pick = rng.next();
    uint32_t nL = (uint32_t)sc.lights.size();
    uint32_t li = uint32_t(u_pick * double(nL));
    if (li >= nL) li = nL - 1;
    const Prim& lp = sc.prims[sc.lights[li]];
    double su = rng.next();
    double sv = rng.next();
    Vec3 point = lp.a + lp.b * su + lp.c * sv;
    Vec3 to = point - h.p;
    double dist2 = len2(to);
    if (dist2 <= 1e-12) return {};
    double dist = std::sqrt(dist2);
    Vec3 ldir = to / dist;
    double cos_s = dot(n, ldir);
    Vec3 ln = cross(lp.b, lp.c);
    double area = len(ln);
    if (area <= 0 || cos_s <= 0) return {};
    ln = ln / area;
    double cos_l = std::fabs(dot(ln, -ldir));
    if (cos_l <= 0) return {};
    rays++;
    Hit sh;
    if (bvh_hit(sc, Ray{h.p, ldir}, TMIN, dist - TMIN, sh)) return {};
    double pdf_pick = 1.0 / double(nL);
    double w = (cos_s * cos_l * area) / (PI * dist2 * pdf_pick);
    return alb * lp.mat.a * w;
}

inline Trace trace_path(const Scene& sc, Ray ray, Rng& rng) {
    Vec3 through{1, 1, 1};
    Vec3 acc{};
    uint64_t rays = 0;
    bool specular = true;
    for (uint32_t bounce = 0; bounce < sc.max_depth; bounce++) {
        rays++;
        Hit h;
        if (!bvh_hit(sc, ray, TMIN, INF, h)) {
            acc = acc + through * sky_color(sc, ray.d);
            break;
        }
        if (h.mat.kind == MAT_LIGHT) {
            if (specular) acc = acc + through * h.mat.a;
            break;
        }
        if (bounce + 1 == sc.max_depth) break;
        Vec3 n = unit(h.n);
        if (h.mat.kind == MAT_LAMBERT || h.mat.kind == MAT_CHECKER) {
            Vec3 alb = albedo_at(h);
            acc = acc + through * sample_lights(sc, h, n, alb, rng, rays);
            Vec3 dir = cosine_dir(n, rng);
            through = through * alb;
            ray = Ray{h.p, dir};
            specular = false;
        } else if (h.mat.kind == MAT_METAL) {
            Vec3 ud = unit(ray.d);
            Vec3 refl = reflect(ud, n);
            if (h.mat.p > 0) refl = refl + random_unit(rng) * h.mat.p;
            refl = unit(refl);
            if (dot(refl, n) <= 0) break;
            through = through * h.mat.a;
            ray = Ray{h.p, refl};
            specular = true;
        } else {
            Vec3 ud = unit(ray.d);
            bool front = dot(ud, n) < 0;
            Vec3 outward = front ? n : -n;
            double ior = h.mat.p;
            double eta = front ? (1.0 / ior) : ior;
            double cos_theta = fmin3(dot(-ud, outward), 1.0);
            double sin_theta = std::sqrt(std::max(0.0, 1.0 - cos_theta * cos_theta));
            bool cannot = eta * sin_theta > 1.0;
            Vec3 dir;
            if (cannot || rng.next() < schlick(cos_theta, eta)) dir = reflect(ud, outward);
            else dir = refract(ud, outward, eta);
            ray = Ray{h.p, dir};
            specular = true;
        }
    }
    return {acc, rays};
}

struct Camera {
    Vec3 from, u, v, w;
    double vp_w, vp_h, focus, lens;
};

inline Camera make_camera(const Scene& sc) {
    Camera c;
    c.from = sc.lookfrom;
    c.w = unit(sc.lookfrom - sc.lookat);
    c.u = unit(cross(sc.vup, c.w));
    c.v = cross(c.w, c.u);
    c.focus = sc.focus > 0 ? sc.focus : len(sc.lookfrom - sc.lookat);
    c.lens = sc.aperture * 0.5;
    double h = std::tan(sc.vfov * PI / 180.0 * 0.5);
    c.vp_h = 2 * h * c.focus;
    c.vp_w = c.vp_h * (double(sc.width) / double(sc.height));
    return c;
}

inline Ray camera_ray(const Camera& c, const Scene& sc, double x, double y, Rng& rng) {
    double u_px = (x + rng.next()) / double(sc.width);
    double v_px = 1.0 - (y + rng.next()) / double(sc.height);
    double ou = (u_px - 0.5) * c.vp_w;
    double ov = (v_px - 0.5) * c.vp_h;
    Vec3 lens{};
    if (c.lens > 0) {
        Vec3 d = random_in_disk(rng);
        lens = c.u * (d.x * c.lens) + c.v * (d.y * c.lens);
    }
    Vec3 orig = c.from + lens;
    Vec3 target = c.from - c.w * c.focus + c.u * ou + c.v * ov;
    return Ray{orig, target - orig};
}

inline double aces(double x) {
    const double a = 2.51, b = 0.03, c = 2.43, d = 0.59, e = 0.14;
    x = x * (a * x + b) / (x * (c * x + d) + e);
    return clamp01(x);
}

inline uint8_t to_byte(double x) {
    if (!(x == x)) x = 0;
    x = aces(x);
    x = std::pow(x, 1.0 / 2.2);
    int v = int(std::floor(x * 255.0 + 0.5));
    if (v < 0) v = 0;
    if (v > 255) v = 255;
    return uint8_t(v);
}

struct Stats {
    uint64_t render_ns = 0, rays = 0;
};

inline void render_rows(const Scene& sc, const Camera& cam, uint32_t y0, uint32_t y1,
                        std::vector<uint8_t>& rgb, uint64_t& rays) {
    for (uint32_t y = y0; y < y1; y++) {
        for (uint32_t x = 0; x < sc.width; x++) {
            Vec3 acc{};
            uint64_t pr = 0;
            for (uint32_t s = 0; s < sc.spp; s++) {
                Rng rng = seed_pixel(sc.seed, x, y, s);
                Ray ray = camera_ray(cam, sc, x, y, rng);
                Trace t = trace_path(sc, ray, rng);
                acc = acc + t.color;
                pr += t.rays;
            }
            acc = acc * (sc.exposure / double(sc.spp));
            size_t i = (size_t(y) * sc.width + x) * 3;
            rgb[i] = to_byte(acc.x);
            rgb[i + 1] = to_byte(acc.y);
            rgb[i + 2] = to_byte(acc.z);
            rays += pr;
        }
    }
}

inline Stats render(const Scene& sc, std::vector<uint8_t>& rgb, int threads) {
    rgb.assign(size_t(sc.width) * sc.height * 3, 0);
    Camera cam = make_camera(sc);
    if (threads < 1) threads = 1;
    auto t0 = std::chrono::steady_clock::now();
    uint64_t rays = 0;
    if (threads == 1) {
        render_rows(sc, cam, 0, sc.height, rgb, rays);
    } else {
        uint32_t rows = sc.height;
        uint32_t chunk = (rows + uint32_t(threads) - 1) / uint32_t(threads);
        std::vector<std::thread> ts;
        std::vector<uint64_t> local(size_t(threads), 0);
        for (int t = 0; t < threads; t++) {
            uint32_t y0 = uint32_t(t) * chunk;
            uint32_t y1 = std::min(rows, y0 + chunk);
            ts.emplace_back([&, t, y0, y1] {
                if (y0 < y1) render_rows(sc, cam, y0, y1, rgb, local[size_t(t)]);
            });
        }
        for (auto& th : ts) th.join();
        for (auto r : local) rays += r;
    }
    auto t1 = std::chrono::steady_clock::now();
    uint64_t ns = uint64_t(std::chrono::duration_cast<std::chrono::nanoseconds>(t1 - t0).count());
    return {ns, rays};
}

inline bool write_ppm(const std::string& path, uint32_t w, uint32_t h, const std::vector<uint8_t>& rgb) {
    std::ofstream f(path, std::ios::binary);
    if (!f) return false;
    f << "P6\n" << w << " " << h << "\n255\n";
    f.write(reinterpret_cast<const char*>(rgb.data()), std::streamsize(rgb.size()));
    return bool(f);
}

inline std::vector<std::string> tokenize(const std::string& text) {
    std::vector<std::string> tok;
    std::string cur;
    for (size_t i = 0; i < text.size(); i++) {
        char c = text[i];
        if (c == '#') {
            if (!cur.empty()) {
                tok.push_back(cur);
                cur.clear();
            }
            while (i < text.size() && text[i] != '\n') i++;
            continue;
        }
        if (c == ' ' || c == '\t' || c == '\n' || c == '\r') {
            if (!cur.empty()) {
                tok.push_back(cur);
                cur.clear();
            }
        } else cur.push_back(c);
    }
    if (!cur.empty()) tok.push_back(cur);
    return tok;
}

inline double num(const std::vector<std::string>& t, size_t i) {
    return i < t.size() ? std::strtod(t[i].c_str(), nullptr) : 0;
}

inline Mat parse_mat(const std::vector<std::string>& t, size_t& i) {
    Mat m;
    std::string k = i < t.size() ? t[i++] : "lambert";
    if (k == "lambert") {
        m.kind = MAT_LAMBERT;
        m.a = {num(t, i), num(t, i + 1), num(t, i + 2)};
        i += 3;
    } else if (k == "metal") {
        m.kind = MAT_METAL;
        m.a = {num(t, i), num(t, i + 1), num(t, i + 2)};
        m.p = num(t, i + 3);
        i += 4;
    } else if (k == "glass") {
        m.kind = MAT_GLASS;
        m.a = {1, 1, 1};
        m.p = num(t, i);
        i += 1;
    } else if (k == "light") {
        m.kind = MAT_LIGHT;
        m.a = {num(t, i), num(t, i + 1), num(t, i + 2)};
        i += 3;
    } else if (k == "checker") {
        m.kind = MAT_CHECKER;
        m.a = {num(t, i), num(t, i + 1), num(t, i + 2)};
        m.b = {num(t, i + 3), num(t, i + 4), num(t, i + 5)};
        m.p = num(t, i + 6);
        i += 7;
    }
    return m;
}

inline bool load_scene(const std::string& path, Scene& sc) {
    std::ifstream f(path);
    if (!f) return false;
    std::ostringstream ss;
    ss << f.rdbuf();
    auto t = tokenize(ss.str());
    size_t i = 0;
    if (i + 1 >= t.size() || t[i] != "brt") return false;
    i += 2;
    while (i < t.size()) {
        std::string k = t[i++];
        if (k == "width") sc.width = uint32_t(num(t, i++));
        else if (k == "height") sc.height = uint32_t(num(t, i++));
        else if (k == "spp") sc.spp = uint32_t(num(t, i++));
        else if (k == "max_depth") sc.max_depth = uint32_t(num(t, i++));
        else if (k == "seed") sc.seed = uint64_t(num(t, i++));
        else if (k == "exposure") sc.exposure = num(t, i++);
        else if (k == "camera") {
            sc.lookfrom = {num(t, i), num(t, i + 1), num(t, i + 2)};
            sc.lookat = {num(t, i + 3), num(t, i + 4), num(t, i + 5)};
            sc.vup = {num(t, i + 6), num(t, i + 7), num(t, i + 8)};
            sc.vfov = num(t, i + 9);
            sc.aperture = num(t, i + 10);
            sc.focus = num(t, i + 11);
            i += 12;
        } else if (k == "sky") {
            sc.zenith = {num(t, i), num(t, i + 1), num(t, i + 2)};
            sc.horizon = {num(t, i + 3), num(t, i + 4), num(t, i + 5)};
            i += 6;
        } else if (k == "sphere") {
            Prim p;
            p.kind = PRIM_SPHERE;
            p.a = {num(t, i), num(t, i + 1), num(t, i + 2)};
            p.b.x = num(t, i + 3);
            i += 4;
            p.mat = parse_mat(t, i);
            sc.prims.push_back(p);
        } else if (k == "quad") {
            Prim p;
            p.kind = PRIM_QUAD;
            p.a = {num(t, i), num(t, i + 1), num(t, i + 2)};
            p.b = {num(t, i + 3), num(t, i + 4), num(t, i + 5)};
            p.c = {num(t, i + 6), num(t, i + 7), num(t, i + 8)};
            i += 9;
            p.mat = parse_mat(t, i);
            sc.prims.push_back(p);
        } else {
            std::cerr << "unknown token: " << k << "\n";
            return false;
        }
    }
    build_bvh(sc);
    return true;
}

}  // namespace brt

static std::string arg_value(int argc, char** argv, const std::string& name) {
    for (int i = 1; i + 1 < argc; i++)
        if (name == argv[i]) return argv[i + 1];
    return {};
}
static bool has_flag(int argc, char** argv, const std::string& name) {
    for (int i = 1; i < argc; i++)
        if (name == argv[i]) return true;
    return false;
}

static long peak_rss_kib() {
    std::ifstream f("/proc/self/status");
    std::string line;
    while (std::getline(f, line)) {
        if (line.rfind("VmHWM:", 0) != 0) continue;
        std::size_t i = 6;
        while (i < line.size() && (line[i] == ' ' || line[i] == '\t')) i++;
        return std::strtol(line.c_str() + i, nullptr, 10);
    }
    return 0;
}

int main(int argc, char** argv) {
    if (has_flag(argc, argv, "--help") || has_flag(argc, argv, "-h") || argc < 2) {
        std::cerr << "usage: brt --scene FILE [--out FILE] [--width N] [--height N] [--spp N]\n"
                     "          [--threads N] [--seed N] [--max-depth N] [--exposure F] [--dry]\n";
        return has_flag(argc, argv, "--help") || has_flag(argc, argv, "-h") ? 0 : 2;
    }
    std::string scene_path = arg_value(argc, argv, "--scene");
    if (scene_path.empty()) {
        std::cerr << "brt: --scene is required\n";
        return 2;
    }
    brt::Scene sc;
    if (!brt::load_scene(scene_path, sc)) {
        std::cerr << "brt: failed to load " << scene_path << "\n";
        return 1;
    }
    auto ov_u = [&](const char* k, uint32_t& dst) {
        auto s = arg_value(argc, argv, k);
        if (!s.empty()) dst = uint32_t(std::strtoul(s.c_str(), nullptr, 10));
    };
    ov_u("--width", sc.width);
    ov_u("--height", sc.height);
    ov_u("--spp", sc.spp);
    ov_u("--max-depth", sc.max_depth);
    auto seed_s = arg_value(argc, argv, "--seed");
    if (!seed_s.empty()) sc.seed = std::strtoull(seed_s.c_str(), nullptr, 10);
    auto exp_s = arg_value(argc, argv, "--exposure");
    if (!exp_s.empty()) sc.exposure = std::strtod(exp_s.c_str(), nullptr);
    int threads = 1;
    auto th = arg_value(argc, argv, "--threads");
    if (!th.empty()) threads = int(std::strtol(th.c_str(), nullptr, 10));
    if (threads < 1) threads = 1;
    std::vector<uint8_t> rgb;
    brt::Stats st = brt::render(sc, rgb, threads);
    std::string out = arg_value(argc, argv, "--out");
    if (!has_flag(argc, argv, "--dry") && !out.empty()) {
        if (!brt::write_ppm(out, sc.width, sc.height, rgb)) {
            std::cerr << "brt: failed to write " << out << "\n";
            return 1;
        }
    }
    std::cerr << "brt render_ns=" << st.render_ns << " rays=" << st.rays
              << " width=" << sc.width << " height=" << sc.height << " spp=" << sc.spp
              << " threads=" << threads << " prims=" << sc.prims.size()
              << " nodes=" << sc.nodes.size() << " rss_kib=" << peak_rss_kib() << "\n";
    return 0;
}
