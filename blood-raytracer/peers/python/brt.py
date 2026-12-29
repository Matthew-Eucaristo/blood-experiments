#!/usr/bin/env python3
"""Python reference peer of blood-raytracer. Same algorithm; for small workloads only."""
from __future__ import annotations

import math
import os
import struct
import sys
import time
from dataclasses import dataclass, field

PI = 3.14159265358979323846
TMIN = 1e-4
INF = 1e30


@dataclass(slots=True)
class V:
    x: float = 0.0
    y: float = 0.0
    z: float = 0.0

    def add(self, b: "V") -> "V":
        return V(self.x + b.x, self.y + b.y, self.z + b.z)

    def sub(self, b: "V") -> "V":
        return V(self.x - b.x, self.y - b.y, self.z - b.z)

    def neg(self) -> "V":
        return V(-self.x, -self.y, -self.z)

    def mul(self, b: "V") -> "V":
        return V(self.x * b.x, self.y * b.y, self.z * b.z)

    def scale(self, s: float) -> "V":
        return V(self.x * s, self.y * s, self.z * s)

    def div(self, s: float) -> "V":
        return V(self.x / s, self.y / s, self.z / s)

    def dot(self, b: "V") -> float:
        return self.x * b.x + self.y * b.y + self.z * b.z

    def cross(self, b: "V") -> "V":
        return V(self.y * b.z - self.z * b.y, self.z * b.x - self.x * b.z, self.x * b.y - self.y * b.x)

    def len2(self) -> float:
        return self.dot(self)

    def length(self) -> float:
        return math.sqrt(self.len2())

    def unit(self) -> "V":
        n = self.length()
        return self.div(n) if n > 0 else V()


def lerp(a: V, b: V, t: float) -> V:
    return a.scale(1 - t).add(b.scale(t))


def reflect(v: V, n: V) -> V:
    return v.sub(n.scale(2 * v.dot(n)))


def clamp01(x: float) -> float:
    return 0.0 if x < 0 else 1.0 if x > 1 else x


@dataclass(slots=True)
class Ray:
    o: V
    d: V

    def at(self, t: float) -> V:
        return self.o.add(self.d.scale(t))


MASK64 = (1 << 64) - 1


class Rng:
    __slots__ = ("s",)

    def __init__(self, s: int):
        self.s = s & MASK64

    def next_u64(self) -> int:
        x = self.s
        x ^= (x >> 12) & MASK64
        x ^= (x << 25) & MASK64
        x ^= (x >> 27) & MASK64
        x &= MASK64
        self.s = x
        return (x * 0x2545F4914F6CDD1D) & MASK64

    def next(self) -> float:
        return (self.next_u64() >> 11) * (1.0 / 9007199254740992.0)


def splitmix64(z: int) -> int:
    z = (z + 0x9E3779B97F4A7C15) & MASK64
    z = ((z ^ (z >> 30)) * 0xBF58476D1CE4E5B9) & MASK64
    z = ((z ^ (z >> 27)) * 0x94D049BB133111EB) & MASK64
    return z ^ (z >> 31)


def seed_pixel(scene_seed: int, x: int, y: int, sample: int) -> Rng:
    z = scene_seed
    z ^= (x * 0x9E3779B97F4A7C15) & MASK64
    z ^= (y * 0xC2B2AE3D27D4EB4F) & MASK64
    z ^= (sample * 0x165667B19E3779F9) & MASK64
    s = splitmix64(z & MASK64)
    if s == 0:
        s = 0x9E3779B97F4A7C15
    return Rng(s)


def random_unit(rng: Rng) -> V:
    z = rng.next() * 2.0 - 1.0
    a = rng.next() * (2.0 * PI)
    r = math.sqrt(max(0.0, 1.0 - z * z))
    return V(r * math.cos(a), r * math.sin(a), z)


def random_in_disk(rng: Rng) -> V:
    r = math.sqrt(rng.next())
    a = rng.next() * (2.0 * PI)
    return V(r * math.cos(a), r * math.sin(a), 0.0)


def cosine_dir(n: V, rng: Rng) -> V:
    r1, r2 = rng.next(), rng.next()
    phi = 2.0 * PI * r1
    x = math.cos(phi) * math.sqrt(r2)
    y = math.sin(phi) * math.sqrt(r2)
    z = math.sqrt(max(0.0, 1.0 - r2))
    w = n.unit()
    helper = V(0.0, 1.0, 0.0) if abs(w.x) > 0.9 else V(1.0, 0.0, 0.0)
    v = w.cross(helper).unit()
    u = v.cross(w)
    return u.scale(x).add(v.scale(y)).add(w.scale(z)).unit()


MAT_LAMBERT, MAT_METAL, MAT_GLASS, MAT_LIGHT, MAT_CHECKER = range(5)
PRIM_SPHERE, PRIM_QUAD = range(2)


@dataclass(slots=True)
class Mat:
    kind: int = MAT_LAMBERT
    a: V = field(default_factory=V)
    b: V = field(default_factory=V)
    p: float = 0.0


@dataclass(slots=True)
class Prim:
    kind: int = PRIM_SPHERE
    a: V = field(default_factory=V)
    b: V = field(default_factory=V)
    c: V = field(default_factory=V)
    mat: Mat = field(default_factory=Mat)


@dataclass(slots=True)
class Aabb:
    mn: V = field(default_factory=lambda: V(INF, INF, INF))
    mx: V = field(default_factory=lambda: V(-INF, -INF, -INF))

    def expand_pt(self, p: V) -> None:
        self.mn = V(min(self.mn.x, p.x), min(self.mn.y, p.y), min(self.mn.z, p.z))
        self.mx = V(max(self.mx.x, p.x), max(self.mx.y, p.y), max(self.mx.z, p.z))

    def expand(self, o: "Aabb") -> None:
        self.expand_pt(o.mn)
        self.expand_pt(o.mx)

    def centroid(self) -> V:
        return self.mn.add(self.mx).scale(0.5)


def prim_bounds(p: Prim) -> Aabb:
    b = Aabb()
    if p.kind == PRIM_SPHERE:
        r = V(p.b.x, p.b.x, p.b.x)
        b.expand_pt(p.a.sub(r))
        b.expand_pt(p.a.add(r))
    else:
        b.expand_pt(p.a)
        b.expand_pt(p.a.add(p.b))
        b.expand_pt(p.a.add(p.c))
        b.expand_pt(p.a.add(p.b).add(p.c))
    pad = 1e-4
    if b.mx.x - b.mn.x < pad:
        b.mn.x -= pad
        b.mx.x += pad
    if b.mx.y - b.mn.y < pad:
        b.mn.y -= pad
        b.mx.y += pad
    if b.mx.z - b.mn.z < pad:
        b.mn.z -= pad
        b.mx.z += pad
    return b


def aabb_hit(b: Aabb, r: Ray, tmin: float, tmax: float) -> bool:
    orig = (r.o.x, r.o.y, r.o.z)
    dirv = (r.d.x, r.d.y, r.d.z)
    mn = (b.mn.x, b.mn.y, b.mn.z)
    mx = (b.mx.x, b.mx.y, b.mx.z)
    for a in range(3):
        inv = 1.0 / dirv[a]
        t0 = (mn[a] - orig[a]) * inv
        t1 = (mx[a] - orig[a]) * inv
        if inv < 0:
            t0, t1 = t1, t0
        tmin = t0 if t0 > tmin else tmin
        tmax = t1 if t1 < tmax else tmax
        if tmax <= tmin:
            return False
    return True


@dataclass(slots=True)
class Hit:
    t: float = 0.0
    p: V = field(default_factory=V)
    n: V = field(default_factory=V)
    mat: Mat = field(default_factory=Mat)
    ok: bool = False


def sphere_hit(p: Prim, r: Ray, tmin: float, tmax: float) -> Hit:
    oc = r.o.sub(p.a)
    a = r.d.len2()
    half_b = oc.dot(r.d)
    c = oc.len2() - p.b.x * p.b.x
    disc = half_b * half_b - a * c
    if disc < 0:
        return Hit()
    s = math.sqrt(disc)
    t = (-half_b - s) / a
    if t < tmin or t > tmax:
        t = (-half_b + s) / a
        if t < tmin or t > tmax:
            return Hit()
    hp = r.at(t)
    outward = hp.sub(p.a).div(p.b.x)
    front = r.d.dot(outward) < 0
    return Hit(t, hp, outward if front else outward.neg(), p.mat, True)


def quad_hit(p: Prim, r: Ray, tmin: float, tmax: float) -> Hit:
    n = p.b.cross(p.c)
    if n.len2() == 0:
        return Hit()
    denom = n.dot(r.d)
    if denom == 0:
        return Hit()
    t = n.dot(p.a.sub(r.o)) / denom
    if t < tmin or t > tmax:
        return Hit()
    w = r.at(t).sub(p.a)
    d00, d01, d11 = p.b.dot(p.b), p.b.dot(p.c), p.c.dot(p.c)
    d20, d21 = w.dot(p.b), w.dot(p.c)
    inv = 1.0 / (d00 * d11 - d01 * d01)
    aa = (d11 * d20 - d01 * d21) * inv
    bb = (d00 * d21 - d01 * d20) * inv
    if aa < 0 or bb < 0 or aa > 1 or bb > 1:
        return Hit()
    outward = n.unit()
    front = r.d.dot(outward) < 0
    return Hit(t, r.at(t), outward if front else outward.neg(), p.mat, True)


def prim_hit(p: Prim, r: Ray, tmin: float, tmax: float) -> Hit:
    return sphere_hit(p, r, tmin, tmax) if p.kind == PRIM_SPHERE else quad_hit(p, r, tmin, tmax)


@dataclass(slots=True)
class BvhNode:
    box: Aabb = field(default_factory=Aabb)
    left: int = 0
    right: int = 0
    start: int = 0
    count: int = 0


@dataclass
class Scene:
    prims: list = field(default_factory=list)
    order: list = field(default_factory=list)
    nodes: list = field(default_factory=list)
    lights: list = field(default_factory=list)
    zenith: V = field(default_factory=V)
    horizon: V = field(default_factory=V)
    lookfrom: V = field(default_factory=V)
    lookat: V = field(default_factory=V)
    vup: V = field(default_factory=lambda: V(0, 1, 0))
    vfov: float = 40.0
    aperture: float = 0.0
    focus: float = 0.0
    exposure: float = 1.0
    width: int = 400
    height: int = 225
    spp: int = 8
    max_depth: int = 8
    seed: int = 1


def bvh_build(sc: Scene, lo: int, hi: int) -> int:
    box, cb = Aabb(), Aabb()
    for i in range(lo, hi):
        pb = prim_bounds(sc.prims[sc.order[i]])
        box.expand(pb)
        cb.expand_pt(pb.centroid())
    n = hi - lo
    nid = len(sc.nodes)
    sc.nodes.append(BvhNode(box=box))
    if n <= 2:
        sc.nodes[nid].start = lo
        sc.nodes[nid].count = n
        return nid
    ext = cb.mx.sub(cb.mn)
    axis = 0
    if ext.y > ext.x and ext.y >= ext.z:
        axis = 1
    elif ext.z > ext.x and ext.z >= ext.y:
        axis = 2

    def key(ia: int):
        c = prim_bounds(sc.prims[ia]).centroid()
        a = c.x if axis == 0 else c.y if axis == 1 else c.z
        return (a, ia)

    sc.order[lo:hi] = sorted(sc.order[lo:hi], key=key)
    mid = lo + n // 2
    L = bvh_build(sc, lo, mid)
    R = bvh_build(sc, mid, hi)
    sc.nodes[nid].left = L
    sc.nodes[nid].right = R
    sc.nodes[nid].count = 0
    return nid


def build_bvh(sc: Scene) -> None:
    sc.order = list(range(len(sc.prims)))
    sc.lights = [i for i, p in enumerate(sc.prims) if p.mat.kind == MAT_LIGHT and p.kind == PRIM_QUAD]
    sc.nodes = []
    if sc.prims:
        bvh_build(sc, 0, len(sc.prims))


def bvh_hit(sc: Scene, r: Ray, tmin: float, tmax: float) -> Hit:
    if not sc.nodes:
        return Hit()
    best = Hit()
    stack = [0]
    while stack:
        node = sc.nodes[stack.pop()]
        if not aabb_hit(node.box, r, tmin, tmax):
            continue
        if node.count > 0:
            for i in range(node.count):
                tmp = prim_hit(sc.prims[sc.order[node.start + i]], r, tmin, tmax)
                if tmp.ok:
                    tmax = tmp.t
                    best = tmp
        else:
            stack.append(node.left)
            stack.append(node.right)
    return best


def albedo_at(h: Hit) -> V:
    if h.mat.kind != MAT_CHECKER:
        return h.mat.a
    s = h.mat.p
    ix = math.floor(h.p.x * s)
    iz = math.floor(h.p.z * s)
    return h.mat.a if ((int(ix) + int(iz)) & 1) == 0 else h.mat.b


def refract(uv: V, n: V, eta: float) -> V:
    cos_theta = min(uv.neg().dot(n), 1.0)
    perp = uv.add(n.scale(cos_theta)).scale(eta)
    para = n.scale(-math.sqrt(abs(1.0 - perp.len2())))
    return perp.add(para)


def schlick(cos_theta: float, eta: float) -> float:
    r0 = (1 - eta) / (1 + eta)
    r0 *= r0
    x = 1 - cos_theta
    x2 = x * x
    return r0 + (1 - r0) * x2 * x2 * x


def sky_color(sc: Scene, d: V) -> V:
    if sc.zenith.x == sc.zenith.y == sc.zenith.z == sc.horizon.x == sc.horizon.y == sc.horizon.z == 0:
        return V()
    u = d.unit()
    return lerp(sc.horizon, sc.zenith, 0.5 * (u.y + 1.0))


def sample_lights(sc: Scene, h: Hit, n: V, alb: V, rng: Rng, rays: list) -> V:
    if not sc.lights:
        return V()
    nL = len(sc.lights)
    li = int(rng.next() * nL)
    if li >= nL:
        li = nL - 1
    lp = sc.prims[sc.lights[li]]
    su, sv = rng.next(), rng.next()
    point = lp.a.add(lp.b.scale(su)).add(lp.c.scale(sv))
    to = point.sub(h.p)
    dist2 = to.len2()
    if dist2 <= 1e-12:
        return V()
    dist = math.sqrt(dist2)
    ldir = to.div(dist)
    cos_s = n.dot(ldir)
    ln = lp.b.cross(lp.c)
    area = ln.length()
    if area <= 0 or cos_s <= 0:
        return V()
    ln = ln.div(area)
    cos_l = abs(ln.dot(ldir.neg()))
    if cos_l <= 0:
        return V()
    rays[0] += 1
    if bvh_hit(sc, Ray(h.p, ldir), TMIN, dist - TMIN).ok:
        return V()
    pdf = 1.0 / nL
    w = (cos_s * cos_l * area) / (PI * dist2 * pdf)
    return alb.mul(lp.mat.a).scale(w)


def trace_path(sc: Scene, ray: Ray, rng: Rng) -> tuple[V, int]:
    through = V(1, 1, 1)
    acc = V()
    rays = 0
    specular = True
    for bounce in range(sc.max_depth):
        rays += 1
        h = bvh_hit(sc, ray, TMIN, INF)
        if not h.ok:
            acc = acc.add(through.mul(sky_color(sc, ray.d)))
            break
        if h.mat.kind == MAT_LIGHT:
            if specular:
                acc = acc.add(through.mul(h.mat.a))
            break
        if bounce + 1 == sc.max_depth:
            break
        n = h.n.unit()
        if h.mat.kind in (MAT_LAMBERT, MAT_CHECKER):
            alb = albedo_at(h)
            rc = [rays]
            acc = acc.add(through.mul(sample_lights(sc, h, n, alb, rng, rc)))
            rays = rc[0]
            d = cosine_dir(n, rng)
            through = through.mul(alb)
            ray = Ray(h.p, d)
            specular = False
        elif h.mat.kind == MAT_METAL:
            ud = ray.d.unit()
            refl = reflect(ud, n)
            if h.mat.p > 0:
                refl = refl.add(random_unit(rng).scale(h.mat.p))
            refl = refl.unit()
            if refl.dot(n) <= 0:
                break
            through = through.mul(h.mat.a)
            ray = Ray(h.p, refl)
            specular = True
        else:
            ud = ray.d.unit()
            front = ud.dot(n) < 0
            outward = n if front else n.neg()
            eta = (1.0 / h.mat.p) if front else h.mat.p
            cos_theta = min(ud.neg().dot(outward), 1.0)
            sin_theta = math.sqrt(max(0.0, 1.0 - cos_theta * cos_theta))
            cannot = eta * sin_theta > 1.0
            if cannot or rng.next() < schlick(cos_theta, eta):
                d = reflect(ud, outward)
            else:
                d = refract(ud, outward, eta)
            ray = Ray(h.p, d)
            specular = True
    return acc, rays


@dataclass(slots=True)
class Camera:
    from_: V
    u: V
    v: V
    w: V
    vp_w: float
    vp_h: float
    focus: float
    lens: float


def make_camera(sc: Scene) -> Camera:
    from_ = sc.lookfrom
    w = from_.sub(sc.lookat).unit()
    u = sc.vup.cross(w).unit()
    v = w.cross(u)
    focus = sc.focus if sc.focus > 0 else from_.sub(sc.lookat).length()
    h = math.tan(sc.vfov * PI / 180.0 * 0.5)
    vp_h = 2 * h * focus
    return Camera(from_, u, v, w, vp_h * (sc.width / sc.height), vp_h, focus, sc.aperture * 0.5)


def camera_ray(cam: Camera, sc: Scene, x: float, y: float, rng: Rng) -> Ray:
    u_px = (x + rng.next()) / sc.width
    v_px = 1.0 - (y + rng.next()) / sc.height
    ou = (u_px - 0.5) * cam.vp_w
    ov = (v_px - 0.5) * cam.vp_h
    lens = V()
    if cam.lens > 0:
        d = random_in_disk(rng)
        lens = cam.u.scale(d.x * cam.lens).add(cam.v.scale(d.y * cam.lens))
    orig = cam.from_.add(lens)
    target = cam.from_.sub(cam.w.scale(cam.focus)).add(cam.u.scale(ou)).add(cam.v.scale(ov))
    return Ray(orig, target.sub(orig))


def aces(x: float) -> float:
    a, b, c, d, e = 2.51, 0.03, 2.43, 0.59, 0.14
    x = x * (a * x + b) / (x * (c * x + d) + e)
    return clamp01(x)


def to_byte(x: float) -> int:
    if x != x:
        x = 0.0
    x = aces(x)
    x = x ** (1.0 / 2.2)
    v = int(math.floor(x * 255.0 + 0.5))
    return 0 if v < 0 else 255 if v > 255 else v


def render(sc: Scene) -> tuple[bytearray, int, int]:
    rgb = bytearray(sc.width * sc.height * 3)
    cam = make_camera(sc)
    t0 = time.perf_counter_ns()
    rays = 0
    for y in range(sc.height):
        for x in range(sc.width):
            acc = V()
            pr = 0
            for s in range(sc.spp):
                rng = seed_pixel(sc.seed, x, y, s)
                ray = camera_ray(cam, sc, float(x), float(y), rng)
                col, tr = trace_path(sc, ray, rng)
                acc = acc.add(col)
                pr += tr
            acc = acc.scale(sc.exposure / sc.spp)
            i = (y * sc.width + x) * 3
            rgb[i] = to_byte(acc.x)
            rgb[i + 1] = to_byte(acc.y)
            rgb[i + 2] = to_byte(acc.z)
            rays += pr
    ns = time.perf_counter_ns() - t0
    return rgb, rays, ns


def tokenize(text: str) -> list[str]:
    tok, cur = [], []
    i, n = 0, len(text)
    while i < n:
        c = text[i]
        if c == "#":
            if cur:
                tok.append("".join(cur))
                cur = []
            while i < n and text[i] != "\n":
                i += 1
            i += 1
            continue
        if c in " \t\n\r":
            if cur:
                tok.append("".join(cur))
                cur = []
        else:
            cur.append(c)
        i += 1
    if cur:
        tok.append("".join(cur))
    return tok


def num(t: list[str], i: int) -> float:
    try:
        return float(t[i])
    except (IndexError, ValueError):
        return 0.0


def parse_mat(t: list[str], i: int) -> tuple[Mat, int]:
    k = t[i] if i < len(t) else "lambert"
    i += 1
    if k == "lambert":
        return Mat(MAT_LAMBERT, V(num(t, i), num(t, i + 1), num(t, i + 2))), i + 3
    if k == "metal":
        return Mat(MAT_METAL, V(num(t, i), num(t, i + 1), num(t, i + 2)), p=num(t, i + 3)), i + 4
    if k == "glass":
        return Mat(MAT_GLASS, V(1, 1, 1), p=num(t, i)), i + 1
    if k == "light":
        return Mat(MAT_LIGHT, V(num(t, i), num(t, i + 1), num(t, i + 2))), i + 3
    if k == "checker":
        return Mat(
            MAT_CHECKER,
            V(num(t, i), num(t, i + 1), num(t, i + 2)),
            V(num(t, i + 3), num(t, i + 4), num(t, i + 5)),
            num(t, i + 6),
        ), i + 7
    return Mat(), i


def load_scene(path: str) -> Scene:
    text = open(path, encoding="utf-8").read()
    t = tokenize(text)
    if len(t) < 2 or t[0] != "brt":
        raise SystemExit("not a brt scene")
    sc = Scene()
    i = 2
    while i < len(t):
        k = t[i]
        i += 1
        if k == "width":
            sc.width = int(num(t, i)); i += 1
        elif k == "height":
            sc.height = int(num(t, i)); i += 1
        elif k == "spp":
            sc.spp = int(num(t, i)); i += 1
        elif k == "max_depth":
            sc.max_depth = int(num(t, i)); i += 1
        elif k == "seed":
            sc.seed = int(num(t, i)); i += 1
        elif k == "exposure":
            sc.exposure = num(t, i); i += 1
        elif k == "camera":
            sc.lookfrom = V(num(t, i), num(t, i + 1), num(t, i + 2))
            sc.lookat = V(num(t, i + 3), num(t, i + 4), num(t, i + 5))
            sc.vup = V(num(t, i + 6), num(t, i + 7), num(t, i + 8))
            sc.vfov, sc.aperture, sc.focus = num(t, i + 9), num(t, i + 10), num(t, i + 11)
            i += 12
        elif k == "sky":
            sc.zenith = V(num(t, i), num(t, i + 1), num(t, i + 2))
            sc.horizon = V(num(t, i + 3), num(t, i + 4), num(t, i + 5))
            i += 6
        elif k == "sphere":
            p = Prim(PRIM_SPHERE, V(num(t, i), num(t, i + 1), num(t, i + 2)), V(num(t, i + 3), 0, 0))
            i += 4
            p.mat, i = parse_mat(t, i)
            sc.prims.append(p)
        elif k == "quad":
            p = Prim(
                PRIM_QUAD,
                V(num(t, i), num(t, i + 1), num(t, i + 2)),
                V(num(t, i + 3), num(t, i + 4), num(t, i + 5)),
                V(num(t, i + 6), num(t, i + 7), num(t, i + 8)),
            )
            i += 9
            p.mat, i = parse_mat(t, i)
            sc.prims.append(p)
        else:
            raise SystemExit(f"unknown token {k}")
    build_bvh(sc)
    return sc


def arg_value(args: list[str], name: str) -> str | None:
    for i, a in enumerate(args):
        if a == name and i + 1 < len(args):
            return args[i + 1]
    return None


def has_flag(args: list[str], name: str) -> bool:
    return name in args


def peak_rss_kib() -> int:
    try:
        with open("/proc/self/status", encoding="ascii") as f:
            for line in f:
                if line.startswith("VmHWM:"):
                    return int(line.split()[1])
    except OSError:
        return 0
    return 0


def write_ppm(path: str, w: int, h: int, rgb: bytearray) -> None:
    with open(path, "wb") as f:
        f.write(f"P6\n{w} {h}\n255\n".encode("ascii"))
        f.write(rgb)


def main() -> int:
    args = sys.argv
    if has_flag(args, "--help") or has_flag(args, "-h") or len(args) < 2:
        print("usage: brt.py --scene FILE [--out FILE] [--width N] [--height N] [--spp N] [--dry]", file=sys.stderr)
        return 0 if has_flag(args, "--help") or has_flag(args, "-h") else 2
    path = arg_value(args, "--scene")
    if not path:
        print("brt: --scene is required", file=sys.stderr)
        return 2
    sc = load_scene(path)
    if s := arg_value(args, "--width"):
        sc.width = int(s)
    if s := arg_value(args, "--height"):
        sc.height = int(s)
    if s := arg_value(args, "--spp"):
        sc.spp = int(s)
    if s := arg_value(args, "--max-depth"):
        sc.max_depth = int(s)
    if s := arg_value(args, "--seed"):
        sc.seed = int(s)
    if s := arg_value(args, "--exposure"):
        sc.exposure = float(s)
    rgb, rays, ns = render(sc)
    out = arg_value(args, "--out") or ""
    if not has_flag(args, "--dry") and out:
        write_ppm(out, sc.width, sc.height, rgb)
    print(
        f"brt render_ns={ns} rays={rays} width={sc.width} height={sc.height} spp={sc.spp} threads=1 prims={len(sc.prims)} nodes={len(sc.nodes)} rss_kib={peak_rss_kib()}",
        file=sys.stderr,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
