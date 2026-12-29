// Rust peer of blood-raytracer. Same algorithm, scene file, RNG, BVH, and
// float64 path as the Blood original. Idiomatic Rust, --release, no hand SIMD.
use std::env;
use std::fs;
use std::io::Write;
use std::sync::Arc;
use std::thread;
use std::time::Instant;

const PI: f64 = 3.14159265358979323846;
const TMIN: f64 = 1e-4;
const INF: f64 = 1e30;

#[derive(Clone, Copy, Default)]
struct Vec3 {
    x: f64,
    y: f64,
    z: f64,
}

impl Vec3 {
    fn new(x: f64, y: f64, z: f64) -> Self {
        Self { x, y, z }
    }
    fn add(self, b: Self) -> Self {
        Self::new(self.x + b.x, self.y + b.y, self.z + b.z)
    }
    fn sub(self, b: Self) -> Self {
        Self::new(self.x - b.x, self.y - b.y, self.z - b.z)
    }
    fn neg(self) -> Self {
        Self::new(-self.x, -self.y, -self.z)
    }
    fn mul(self, b: Self) -> Self {
        Self::new(self.x * b.x, self.y * b.y, self.z * b.z)
    }
    fn scale(self, s: f64) -> Self {
        Self::new(self.x * s, self.y * s, self.z * s)
    }
    fn div(self, s: f64) -> Self {
        Self::new(self.x / s, self.y / s, self.z / s)
    }
    fn dot(self, b: Self) -> f64 {
        self.x * b.x + self.y * b.y + self.z * b.z
    }
    fn cross(self, b: Self) -> Self {
        Self::new(
            self.y * b.z - self.z * b.y,
            self.z * b.x - self.x * b.z,
            self.x * b.y - self.y * b.x,
        )
    }
    fn len2(self) -> f64 {
        self.dot(self)
    }
    fn len(self) -> f64 {
        self.len2().sqrt()
    }
    fn unit(self) -> Self {
        let n = self.len();
        if n > 0.0 {
            self.div(n)
        } else {
            Self::default()
        }
    }
}

fn lerp(a: Vec3, b: Vec3, t: f64) -> Vec3 {
    a.scale(1.0 - t).add(b.scale(t))
}
fn reflect(v: Vec3, n: Vec3) -> Vec3 {
    v.sub(n.scale(2.0 * v.dot(n)))
}
fn clamp01(x: f64) -> f64 {
    if x < 0.0 {
        0.0
    } else if x > 1.0 {
        1.0
    } else {
        x
    }
}

#[derive(Clone, Copy)]
struct Ray {
    o: Vec3,
    d: Vec3,
}
impl Ray {
    fn at(self, t: f64) -> Vec3 {
        self.o.add(self.d.scale(t))
    }
}

struct Rng {
    s: u64,
}
impl Rng {
    fn next_u64(&mut self) -> u64 {
        let mut x = self.s;
        x ^= x >> 12;
        x ^= x << 25;
        x ^= x >> 27;
        self.s = x;
        x.wrapping_mul(0x2545F4914F6CDD1D)
    }
    fn next(&mut self) -> f64 {
        (self.next_u64() >> 11) as f64 * (1.0 / 9007199254740992.0)
    }
}

fn splitmix64(mut z: u64) -> u64 {
    z = z.wrapping_add(0x9E3779B97F4A7C15);
    z = (z ^ (z >> 30)).wrapping_mul(0xBF58476D1CE4E5B9);
    z = (z ^ (z >> 27)).wrapping_mul(0x94D049BB133111EB);
    z ^ (z >> 31)
}

fn seed_pixel(scene_seed: u64, x: u32, y: u32, sample: u32) -> Rng {
    let mut z = scene_seed;
    z ^= (x as u64).wrapping_mul(0x9E3779B97F4A7C15);
    z ^= (y as u64).wrapping_mul(0xC2B2AE3D27D4EB4F);
    z ^= (sample as u64).wrapping_mul(0x165667B19E3779F9);
    let mut s = splitmix64(z);
    if s == 0 {
        s = 0x9E3779B97F4A7C15;
    }
    Rng { s }
}

fn random_unit(rng: &mut Rng) -> Vec3 {
    let z = rng.next() * 2.0 - 1.0;
    let a = rng.next() * (2.0 * PI);
    let r = (1.0 - z * z).max(0.0).sqrt();
    Vec3::new(r * a.cos(), r * a.sin(), z)
}
fn random_in_disk(rng: &mut Rng) -> Vec3 {
    let r = rng.next().sqrt();
    let a = rng.next() * (2.0 * PI);
    Vec3::new(r * a.cos(), r * a.sin(), 0.0)
}
fn cosine_dir(n: Vec3, rng: &mut Rng) -> Vec3 {
    let r1 = rng.next();
    let r2 = rng.next();
    let phi = 2.0 * PI * r1;
    let x = phi.cos() * r2.sqrt();
    let y = phi.sin() * r2.sqrt();
    let z = (1.0 - r2).max(0.0).sqrt();
    let w = n.unit();
    let helper = if w.x.abs() > 0.9 {
        Vec3::new(0.0, 1.0, 0.0)
    } else {
        Vec3::new(1.0, 0.0, 0.0)
    };
    let v = w.cross(helper).unit();
    let u = v.cross(w);
    u.scale(x).add(v.scale(y)).add(w.scale(z)).unit()
}

#[derive(Clone, Copy, PartialEq)]
enum MatKind {
    Lambert,
    Metal,
    Glass,
    Light,
    Checker,
}
#[derive(Clone, Copy)]
struct Mat {
    kind: MatKind,
    a: Vec3,
    b: Vec3,
    p: f64,
}
#[derive(Clone, Copy, PartialEq)]
enum PrimKind {
    Sphere,
    Quad,
}
#[derive(Clone, Copy)]
struct Prim {
    kind: PrimKind,
    a: Vec3,
    b: Vec3,
    c: Vec3,
    mat: Mat,
}
#[derive(Clone, Copy)]
struct Aabb {
    mn: Vec3,
    mx: Vec3,
}
impl Aabb {
    fn empty() -> Self {
        Self {
            mn: Vec3::new(INF, INF, INF),
            mx: Vec3::new(-INF, -INF, -INF),
        }
    }
    fn expand_pt(&mut self, p: Vec3) {
        self.mn = Vec3::new(self.mn.x.min(p.x), self.mn.y.min(p.y), self.mn.z.min(p.z));
        self.mx = Vec3::new(self.mx.x.max(p.x), self.mx.y.max(p.y), self.mx.z.max(p.z));
    }
    fn expand(&mut self, o: Aabb) {
        self.expand_pt(o.mn);
        self.expand_pt(o.mx);
    }
    fn centroid(self) -> Vec3 {
        self.mn.add(self.mx).scale(0.5)
    }
}

fn prim_bounds(p: &Prim) -> Aabb {
    let mut b = Aabb::empty();
    if p.kind == PrimKind::Sphere {
        let r = Vec3::new(p.b.x, p.b.x, p.b.x);
        b.expand_pt(p.a.sub(r));
        b.expand_pt(p.a.add(r));
    } else {
        b.expand_pt(p.a);
        b.expand_pt(p.a.add(p.b));
        b.expand_pt(p.a.add(p.c));
        b.expand_pt(p.a.add(p.b).add(p.c));
    }
    let pad = 1e-4;
    if b.mx.x - b.mn.x < pad {
        b.mn.x -= pad;
        b.mx.x += pad;
    }
    if b.mx.y - b.mn.y < pad {
        b.mn.y -= pad;
        b.mx.y += pad;
    }
    if b.mx.z - b.mn.z < pad {
        b.mn.z -= pad;
        b.mx.z += pad;
    }
    b
}

fn aabb_axis(orig: f64, dir: f64, mn: f64, mx: f64, tmin: &mut f64, tmax: &mut f64) -> bool {
    let inv = 1.0 / dir;
    let mut t0 = (mn - orig) * inv;
    let mut t1 = (mx - orig) * inv;
    if inv < 0.0 {
        std::mem::swap(&mut t0, &mut t1);
    }
    if t0 > *tmin {
        *tmin = t0;
    }
    if t1 < *tmax {
        *tmax = t1;
    }
    *tmax > *tmin
}

fn aabb_hit(b: Aabb, r: Ray, mut tmin: f64, mut tmax: f64) -> bool {
    aabb_axis(r.o.x, r.d.x, b.mn.x, b.mx.x, &mut tmin, &mut tmax)
        && aabb_axis(r.o.y, r.d.y, b.mn.y, b.mx.y, &mut tmin, &mut tmax)
        && aabb_axis(r.o.z, r.d.z, b.mn.z, b.mx.z, &mut tmin, &mut tmax)
}

#[derive(Clone, Copy)]
struct Hit {
    t: f64,
    p: Vec3,
    n: Vec3,
    mat: Mat,
}

fn sphere_hit(p: &Prim, r: Ray, tmin: f64, tmax: f64) -> Option<Hit> {
    let oc = r.o.sub(p.a);
    let a = r.d.len2();
    let half_b = oc.dot(r.d);
    let c = oc.len2() - p.b.x * p.b.x;
    let disc = half_b * half_b - a * c;
    if disc < 0.0 {
        return None;
    }
    let s = disc.sqrt();
    let mut t = (-half_b - s) / a;
    if t < tmin || t > tmax {
        t = (-half_b + s) / a;
        if t < tmin || t > tmax {
            return None;
        }
    }
    let hp = r.at(t);
    let outward = hp.sub(p.a).div(p.b.x);
    let front = r.d.dot(outward) < 0.0;
    Some(Hit {
        t,
        p: hp,
        n: if front { outward } else { outward.neg() },
        mat: p.mat,
    })
}

fn quad_hit(p: &Prim, r: Ray, tmin: f64, tmax: f64) -> Option<Hit> {
    let n = p.b.cross(p.c);
    if n.len2() == 0.0 {
        return None;
    }
    let denom = n.dot(r.d);
    if denom == 0.0 {
        return None;
    }
    let t = n.dot(p.a.sub(r.o)) / denom;
    if t < tmin || t > tmax {
        return None;
    }
    let w = r.at(t).sub(p.a);
    let d00 = p.b.dot(p.b);
    let d01 = p.b.dot(p.c);
    let d11 = p.c.dot(p.c);
    let d20 = w.dot(p.b);
    let d21 = w.dot(p.c);
    let inv = 1.0 / (d00 * d11 - d01 * d01);
    let aa = (d11 * d20 - d01 * d21) * inv;
    let bb = (d00 * d21 - d01 * d20) * inv;
    if aa < 0.0 || bb < 0.0 || aa > 1.0 || bb > 1.0 {
        return None;
    }
    let outward = n.unit();
    let front = r.d.dot(outward) < 0.0;
    Some(Hit {
        t,
        p: r.at(t),
        n: if front { outward } else { outward.neg() },
        mat: p.mat,
    })
}

fn prim_hit(p: &Prim, r: Ray, tmin: f64, tmax: f64) -> Option<Hit> {
    if p.kind == PrimKind::Sphere {
        sphere_hit(p, r, tmin, tmax)
    } else {
        quad_hit(p, r, tmin, tmax)
    }
}

#[derive(Clone, Copy)]
struct BvhNode {
    box_: Aabb,
    left: u32,
    right: u32,
    start: u32,
    count: u32,
}

struct Scene {
    prims: Vec<Prim>,
    order: Vec<u32>,
    nodes: Vec<BvhNode>,
    lights: Vec<u32>,
    zenith: Vec3,
    horizon: Vec3,
    lookfrom: Vec3,
    lookat: Vec3,
    vup: Vec3,
    vfov: f64,
    aperture: f64,
    focus: f64,
    exposure: f64,
    width: u32,
    height: u32,
    spp: u32,
    max_depth: u32,
    seed: u64,
}

impl Default for Scene {
    fn default() -> Self {
        Self {
            prims: vec![],
            order: vec![],
            nodes: vec![],
            lights: vec![],
            zenith: Vec3::default(),
            horizon: Vec3::default(),
            lookfrom: Vec3::default(),
            lookat: Vec3::default(),
            vup: Vec3::new(0.0, 1.0, 0.0),
            vfov: 40.0,
            aperture: 0.0,
            focus: 0.0,
            exposure: 1.0,
            width: 400,
            height: 225,
            spp: 8,
            max_depth: 8,
            seed: 1,
        }
    }
}

fn axis_of(c: Vec3, axis: i32) -> f64 {
    if axis == 0 {
        c.x
    } else if axis == 1 {
        c.y
    } else {
        c.z
    }
}

fn bvh_build(sc: &mut Scene, lo: u32, hi: u32) -> u32 {
    let mut box_ = Aabb::empty();
    let mut cb = Aabb::empty();
    for i in lo..hi {
        let pb = prim_bounds(&sc.prims[sc.order[i as usize] as usize]);
        box_.expand(pb);
        cb.expand_pt(pb.centroid());
    }
    let n = hi - lo;
    let id = sc.nodes.len() as u32;
    sc.nodes.push(BvhNode {
        box_,
        left: 0,
        right: 0,
        start: 0,
        count: 0,
    });
    if n <= 2 {
        sc.nodes[id as usize].start = lo;
        sc.nodes[id as usize].count = n;
        return id;
    }
    let ext = cb.mx.sub(cb.mn);
    let axis = if ext.y > ext.x && ext.y >= ext.z {
        1
    } else if ext.z > ext.x && ext.z >= ext.y {
        2
    } else {
        0
    };
    sc.order[lo as usize..hi as usize].sort_by(|&ia, &ib| {
        let ca = prim_bounds(&sc.prims[ia as usize]).centroid();
        let cb2 = prim_bounds(&sc.prims[ib as usize]).centroid();
        let a = axis_of(ca, axis);
        let b = axis_of(cb2, axis);
        a.partial_cmp(&b).unwrap_or(std::cmp::Ordering::Equal).then(ia.cmp(&ib))
    });
    let mid = lo + n / 2;
    let left = bvh_build(sc, lo, mid);
    let right = bvh_build(sc, mid, hi);
    sc.nodes[id as usize].left = left;
    sc.nodes[id as usize].right = right;
    sc.nodes[id as usize].count = 0;
    id
}

fn build_bvh(sc: &mut Scene) {
    sc.order = (0..sc.prims.len() as u32).collect();
    sc.lights.clear();
    for i in 0..sc.prims.len() {
        if sc.prims[i].mat.kind == MatKind::Light && sc.prims[i].kind == PrimKind::Quad {
            sc.lights.push(i as u32);
        }
    }
    sc.nodes.clear();
    if !sc.prims.is_empty() {
        bvh_build(sc, 0, sc.prims.len() as u32);
    }
}

fn bvh_hit(sc: &Scene, r: Ray, tmin: f64, mut tmax: f64) -> Option<Hit> {
    if sc.nodes.is_empty() {
        return None;
    }
    let mut hit = None;
    let mut stack = [0u32; 64];
    let mut sp = 0usize;
    stack[sp] = 0;
    sp += 1;
    while sp > 0 {
        sp -= 1;
        let node = &sc.nodes[stack[sp] as usize];
        if !aabb_hit(node.box_, r, tmin, tmax) {
            continue;
        }
        if node.count > 0 {
            for i in 0..node.count {
                if let Some(tmp) = prim_hit(
                    &sc.prims[sc.order[(node.start + i) as usize] as usize],
                    r,
                    tmin,
                    tmax,
                ) {
                    tmax = tmp.t;
                    hit = Some(tmp);
                }
            }
        } else if sp < 62 {
            stack[sp] = node.left;
            sp += 1;
            stack[sp] = node.right;
            sp += 1;
        }
    }
    hit
}

fn albedo_at(h: &Hit) -> Vec3 {
    if h.mat.kind != MatKind::Checker {
        return h.mat.a;
    }
    let s = h.mat.p;
    let ix = (h.p.x * s).floor() as i64;
    let iz = (h.p.z * s).floor() as i64;
    if ((ix + iz) & 1) == 0 {
        h.mat.a
    } else {
        h.mat.b
    }
}

fn refract(uv: Vec3, n: Vec3, eta: f64) -> Vec3 {
    let cos_theta = uv.neg().dot(n).min(1.0);
    let perp = uv.add(n.scale(cos_theta)).scale(eta);
    let para = n.scale(-(1.0 - perp.len2()).abs().sqrt());
    perp.add(para)
}
fn schlick(cos_theta: f64, eta: f64) -> f64 {
    let mut r0 = (1.0 - eta) / (1.0 + eta);
    r0 *= r0;
    let x = 1.0 - cos_theta;
    let x2 = x * x;
    r0 + (1.0 - r0) * x2 * x2 * x
}

fn sky_color(sc: &Scene, d: Vec3) -> Vec3 {
    if sc.zenith.x == 0.0
        && sc.zenith.y == 0.0
        && sc.zenith.z == 0.0
        && sc.horizon.x == 0.0
        && sc.horizon.y == 0.0
        && sc.horizon.z == 0.0
    {
        return Vec3::default();
    }
    let u = d.unit();
    lerp(sc.horizon, sc.zenith, 0.5 * (u.y + 1.0))
}

fn sample_lights(sc: &Scene, h: &Hit, n: Vec3, alb: Vec3, rng: &mut Rng, rays: &mut u64) -> Vec3 {
    if sc.lights.is_empty() {
        return Vec3::default();
    }
    let n_l = sc.lights.len() as u32;
    let mut li = (rng.next() * n_l as f64) as u32;
    if li >= n_l {
        li = n_l - 1;
    }
    let lp = sc.prims[sc.lights[li as usize] as usize];
    let su = rng.next();
    let sv = rng.next();
    let point = lp.a.add(lp.b.scale(su)).add(lp.c.scale(sv));
    let to = point.sub(h.p);
    let dist2 = to.len2();
    if dist2 <= 1e-12 {
        return Vec3::default();
    }
    let dist = dist2.sqrt();
    let ldir = to.div(dist);
    let cos_s = n.dot(ldir);
    let mut ln = lp.b.cross(lp.c);
    let area = ln.len();
    if area <= 0.0 || cos_s <= 0.0 {
        return Vec3::default();
    }
    ln = ln.div(area);
    let cos_l = ln.dot(ldir.neg()).abs();
    if cos_l <= 0.0 {
        return Vec3::default();
    }
    *rays += 1;
    if bvh_hit(sc, Ray { o: h.p, d: ldir }, TMIN, dist - TMIN).is_some() {
        return Vec3::default();
    }
    let pdf_pick = 1.0 / n_l as f64;
    let w = (cos_s * cos_l * area) / (PI * dist2 * pdf_pick);
    alb.mul(lp.mat.a).scale(w)
}

fn trace_path(sc: &Scene, mut ray: Ray, rng: &mut Rng) -> (Vec3, u64) {
    let mut through = Vec3::new(1.0, 1.0, 1.0);
    let mut acc = Vec3::default();
    let mut rays = 0u64;
    let mut specular = true;
    for bounce in 0..sc.max_depth {
        rays += 1;
        let Some(h) = bvh_hit(sc, ray, TMIN, INF) else {
            acc = acc.add(through.mul(sky_color(sc, ray.d)));
            break;
        };
        if h.mat.kind == MatKind::Light {
            if specular {
                acc = acc.add(through.mul(h.mat.a));
            }
            break;
        }
        if bounce + 1 == sc.max_depth {
            break;
        }
        let n = h.n.unit();
        if h.mat.kind == MatKind::Lambert || h.mat.kind == MatKind::Checker {
            let alb = albedo_at(&h);
            acc = acc.add(through.mul(sample_lights(sc, &h, n, alb, rng, &mut rays)));
            let dir = cosine_dir(n, rng);
            through = through.mul(alb);
            ray = Ray { o: h.p, d: dir };
            specular = false;
        } else if h.mat.kind == MatKind::Metal {
            let ud = ray.d.unit();
            let mut refl = reflect(ud, n);
            if h.mat.p > 0.0 {
                refl = refl.add(random_unit(rng).scale(h.mat.p));
            }
            refl = refl.unit();
            if refl.dot(n) <= 0.0 {
                break;
            }
            through = through.mul(h.mat.a);
            ray = Ray { o: h.p, d: refl };
            specular = true;
        } else {
            let ud = ray.d.unit();
            let front = ud.dot(n) < 0.0;
            let outward = if front { n } else { n.neg() };
            let eta = if front { 1.0 / h.mat.p } else { h.mat.p };
            let cos_theta = ud.neg().dot(outward).min(1.0);
            let sin_theta = (1.0 - cos_theta * cos_theta).max(0.0).sqrt();
            let cannot = eta * sin_theta > 1.0;
            let dir = if cannot || rng.next() < schlick(cos_theta, eta) {
                reflect(ud, outward)
            } else {
                refract(ud, outward, eta)
            };
            ray = Ray { o: h.p, d: dir };
            specular = true;
        }
    }
    (acc, rays)
}

#[derive(Clone, Copy)]
struct Camera {
    from: Vec3,
    u: Vec3,
    v: Vec3,
    w: Vec3,
    vp_w: f64,
    vp_h: f64,
    focus: f64,
    lens: f64,
}

fn make_camera(sc: &Scene) -> Camera {
    let from = sc.lookfrom;
    let w = from.sub(sc.lookat).unit();
    let u = sc.vup.cross(w).unit();
    let v = w.cross(u);
    let focus = if sc.focus > 0.0 {
        sc.focus
    } else {
        from.sub(sc.lookat).len()
    };
    let h = (sc.vfov * PI / 180.0 * 0.5).tan();
    let vp_h = 2.0 * h * focus;
    Camera {
        from,
        u,
        v,
        w,
        vp_w: vp_h * (sc.width as f64 / sc.height as f64),
        vp_h,
        focus,
        lens: sc.aperture * 0.5,
    }
}

fn camera_ray(cam: Camera, sc: &Scene, x: f64, y: f64, rng: &mut Rng) -> Ray {
    let u_px = (x + rng.next()) / sc.width as f64;
    let v_px = 1.0 - (y + rng.next()) / sc.height as f64;
    let ou = (u_px - 0.5) * cam.vp_w;
    let ov = (v_px - 0.5) * cam.vp_h;
    let mut lens = Vec3::default();
    if cam.lens > 0.0 {
        let d = random_in_disk(rng);
        lens = cam.u.scale(d.x * cam.lens).add(cam.v.scale(d.y * cam.lens));
    }
    let orig = cam.from.add(lens);
    let target = cam
        .from
        .sub(cam.w.scale(cam.focus))
        .add(cam.u.scale(ou))
        .add(cam.v.scale(ov));
    Ray {
        o: orig,
        d: target.sub(orig),
    }
}

fn aces(mut x: f64) -> f64 {
    const A: f64 = 2.51;
    const B: f64 = 0.03;
    const C: f64 = 2.43;
    const D: f64 = 0.59;
    const E: f64 = 0.14;
    x = x * (A * x + B) / (x * (C * x + D) + E);
    clamp01(x)
}
fn to_byte(mut x: f64) -> u8 {
    if x != x {
        x = 0.0;
    }
    x = aces(x);
    x = x.powf(1.0 / 2.2);
    let v = (x * 255.0 + 0.5).floor() as i32;
    v.clamp(0, 255) as u8
}

fn render_rows(sc: &Scene, cam: Camera, y0: u32, y1: u32, rgb: &mut [u8]) -> u64 {
    let mut rays = 0u64;
    for y in y0..y1 {
        for x in 0..sc.width {
            let mut acc = Vec3::default();
            let mut pr = 0u64;
            for s in 0..sc.spp {
                let mut rng = seed_pixel(sc.seed, x, y, s);
                let ray = camera_ray(cam, sc, x as f64, y as f64, &mut rng);
                let (col, tr) = trace_path(sc, ray, &mut rng);
                acc = acc.add(col);
                pr += tr;
            }
            acc = acc.scale(sc.exposure / sc.spp as f64);
            let i = ((y as usize) * sc.width as usize + x as usize) * 3;
            rgb[i] = to_byte(acc.x);
            rgb[i + 1] = to_byte(acc.y);
            rgb[i + 2] = to_byte(acc.z);
            rays += pr;
        }
    }
    rays
}

fn render(sc: Arc<Scene>, threads: usize) -> (Vec<u8>, u64, u64) {
    let w = sc.width as usize;
    let h = sc.height as usize;
    let mut rgb = vec![0u8; w * h * 3];
    let cam = make_camera(&sc);
    let t0 = Instant::now();
    let rays = if threads <= 1 {
        render_rows(&sc, cam, 0, sc.height, &mut rgb)
    } else {
        let chunk = ((sc.height as usize) + threads - 1) / threads;
        thread::scope(|scope| {
            let chunks: Vec<(u32, u32)> = (0..threads)
                .map(|t| {
                    let y0 = (t * chunk) as u32;
                    let y1 = sc.height.min(y0 + chunk as u32);
                    (y0, y1)
                })
                .collect();
            let mut jobs = vec![];
            for t in 0..threads {
                let (y0, y1) = chunks[t];
                if y0 >= y1 {
                    continue;
                }
                let sc = &sc;
                jobs.push(scope.spawn(move || {
                    let mut buf = vec![0u8; w * h * 3];
                    let r = render_rows(sc, cam, y0, y1, &mut buf);
                    (y0, y1, buf, r)
                }));
            }
            let mut total = 0u64;
            for job in jobs {
                let (y0, y1, buf, r) = job.join().unwrap();
                let start = y0 as usize * w * 3;
                let end = y1 as usize * w * 3;
                rgb[start..end].copy_from_slice(&buf[start..end]);
                total += r;
            }
            total
        })
    };
    let ns = t0.elapsed().as_nanos() as u64;
    (rgb, rays, ns)
}

fn tokenize(text: &str) -> Vec<String> {
    let b = text.as_bytes();
    let mut tok = vec![];
    let mut cur = String::new();
    let mut i = 0usize;
    while i < b.len() {
        let c = b[i] as char;
        if c == '#' {
            if !cur.is_empty() {
                tok.push(std::mem::take(&mut cur));
            }
            while i < b.len() && b[i] != b'\n' {
                i += 1;
            }
            i += 1;
            continue;
        }
        if c == ' ' || c == '\t' || c == '\n' || c == '\r' {
            if !cur.is_empty() {
                tok.push(std::mem::take(&mut cur));
            }
        } else {
            cur.push(c);
        }
        i += 1;
    }
    if !cur.is_empty() {
        tok.push(cur);
    }
    tok
}

fn num(t: &[String], i: usize) -> f64 {
    t.get(i).and_then(|s| s.parse().ok()).unwrap_or(0.0)
}

fn parse_mat(t: &[String], i: &mut usize) -> Mat {
    let k = if *i < t.len() {
        let s = t[*i].clone();
        *i += 1;
        s
    } else {
        "lambert".into()
    };
    let mut m = Mat {
        kind: MatKind::Lambert,
        a: Vec3::default(),
        b: Vec3::default(),
        p: 0.0,
    };
    match k.as_str() {
        "lambert" => {
            m.kind = MatKind::Lambert;
            m.a = Vec3::new(num(t, *i), num(t, *i + 1), num(t, *i + 2));
            *i += 3;
        }
        "metal" => {
            m.kind = MatKind::Metal;
            m.a = Vec3::new(num(t, *i), num(t, *i + 1), num(t, *i + 2));
            m.p = num(t, *i + 3);
            *i += 4;
        }
        "glass" => {
            m.kind = MatKind::Glass;
            m.a = Vec3::new(1.0, 1.0, 1.0);
            m.p = num(t, *i);
            *i += 1;
        }
        "light" => {
            m.kind = MatKind::Light;
            m.a = Vec3::new(num(t, *i), num(t, *i + 1), num(t, *i + 2));
            *i += 3;
        }
        "checker" => {
            m.kind = MatKind::Checker;
            m.a = Vec3::new(num(t, *i), num(t, *i + 1), num(t, *i + 2));
            m.b = Vec3::new(num(t, *i + 3), num(t, *i + 4), num(t, *i + 5));
            m.p = num(t, *i + 6);
            *i += 7;
        }
        _ => {}
    }
    m
}

fn load_scene(path: &str) -> Option<Scene> {
    let text = fs::read_to_string(path).ok()?;
    let t = tokenize(&text);
    if t.len() < 2 || t[0] != "brt" {
        return None;
    }
    let mut sc = Scene::default();
    let mut i = 2usize;
    while i < t.len() {
        let k = t[i].clone();
        i += 1;
        match k.as_str() {
            "width" => {
                sc.width = num(&t, i) as u32;
                i += 1;
            }
            "height" => {
                sc.height = num(&t, i) as u32;
                i += 1;
            }
            "spp" => {
                sc.spp = num(&t, i) as u32;
                i += 1;
            }
            "max_depth" => {
                sc.max_depth = num(&t, i) as u32;
                i += 1;
            }
            "seed" => {
                sc.seed = num(&t, i) as u64;
                i += 1;
            }
            "exposure" => {
                sc.exposure = num(&t, i);
                i += 1;
            }
            "camera" => {
                sc.lookfrom = Vec3::new(num(&t, i), num(&t, i + 1), num(&t, i + 2));
                sc.lookat = Vec3::new(num(&t, i + 3), num(&t, i + 4), num(&t, i + 5));
                sc.vup = Vec3::new(num(&t, i + 6), num(&t, i + 7), num(&t, i + 8));
                sc.vfov = num(&t, i + 9);
                sc.aperture = num(&t, i + 10);
                sc.focus = num(&t, i + 11);
                i += 12;
            }
            "sky" => {
                sc.zenith = Vec3::new(num(&t, i), num(&t, i + 1), num(&t, i + 2));
                sc.horizon = Vec3::new(num(&t, i + 3), num(&t, i + 4), num(&t, i + 5));
                i += 6;
            }
            "sphere" => {
                let mut p = Prim {
                    kind: PrimKind::Sphere,
                    a: Vec3::new(num(&t, i), num(&t, i + 1), num(&t, i + 2)),
                    b: Vec3::new(num(&t, i + 3), 0.0, 0.0),
                    c: Vec3::default(),
                    mat: Mat {
                        kind: MatKind::Lambert,
                        a: Vec3::default(),
                        b: Vec3::default(),
                        p: 0.0,
                    },
                };
                i += 4;
                p.mat = parse_mat(&t, &mut i);
                sc.prims.push(p);
            }
            "quad" => {
                let mut p = Prim {
                    kind: PrimKind::Quad,
                    a: Vec3::new(num(&t, i), num(&t, i + 1), num(&t, i + 2)),
                    b: Vec3::new(num(&t, i + 3), num(&t, i + 4), num(&t, i + 5)),
                    c: Vec3::new(num(&t, i + 6), num(&t, i + 7), num(&t, i + 8)),
                    mat: Mat {
                        kind: MatKind::Lambert,
                        a: Vec3::default(),
                        b: Vec3::default(),
                        p: 0.0,
                    },
                };
                i += 9;
                p.mat = parse_mat(&t, &mut i);
                sc.prims.push(p);
            }
            _ => return None,
        }
    }
    build_bvh(&mut sc);
    Some(sc)
}

fn arg_value(args: &[String], name: &str) -> Option<String> {
    args.windows(2)
        .find(|w| w[0] == name)
        .map(|w| w[1].clone())
}
fn has_flag(args: &[String], name: &str) -> bool {
    args.iter().any(|a| a == name)
}

fn write_ppm(path: &str, w: u32, h: u32, rgb: &[u8]) -> bool {
    let mut f = match fs::File::create(path) {
        Ok(f) => f,
        Err(_) => return false,
    };
    if write!(f, "P6\n{w} {h}\n255\n").is_err() {
        return false;
    }
    f.write_all(rgb).is_ok()
}

fn peak_rss_kib() -> u64 {
    let Ok(text) = fs::read_to_string("/proc/self/status") else {
        return 0;
    };
    for line in text.lines() {
        if let Some(rest) = line.strip_prefix("VmHWM:") {
            return rest.split_whitespace().next().and_then(|s| s.parse().ok()).unwrap_or(0);
        }
    }
    0
}

fn main() {
    let args: Vec<String> = env::args().collect();
    if has_flag(&args, "--help") || has_flag(&args, "-h") || args.len() < 2 {
        eprintln!(
            "usage: brt --scene FILE [--out FILE] [--width N] [--height N] [--spp N]\n          [--threads N] [--seed N] [--max-depth N] [--exposure F] [--dry]"
        );
        std::process::exit(if has_flag(&args, "--help") || has_flag(&args, "-h") {
            0
        } else {
            2
        });
    }
    let scene_path = match arg_value(&args, "--scene") {
        Some(p) => p,
        None => {
            eprintln!("brt: --scene is required");
            std::process::exit(2);
        }
    };
    let mut sc = match load_scene(&scene_path) {
        Some(s) => s,
        None => {
            eprintln!("brt: failed to load {scene_path}");
            std::process::exit(1);
        }
    };
    if let Some(s) = arg_value(&args, "--width") {
        sc.width = s.parse().unwrap_or(sc.width);
    }
    if let Some(s) = arg_value(&args, "--height") {
        sc.height = s.parse().unwrap_or(sc.height);
    }
    if let Some(s) = arg_value(&args, "--spp") {
        sc.spp = s.parse().unwrap_or(sc.spp);
    }
    if let Some(s) = arg_value(&args, "--max-depth") {
        sc.max_depth = s.parse().unwrap_or(sc.max_depth);
    }
    if let Some(s) = arg_value(&args, "--seed") {
        sc.seed = s.parse().unwrap_or(sc.seed);
    }
    if let Some(s) = arg_value(&args, "--exposure") {
        sc.exposure = s.parse().unwrap_or(sc.exposure);
    }
    let mut threads: usize = arg_value(&args, "--threads")
        .and_then(|s| s.parse().ok())
        .unwrap_or(1);
    if threads < 1 {
        threads = 1;
    }
    let width = sc.width;
    let height = sc.height;
    let spp = sc.spp;
    let prims = sc.prims.len();
    let nodes = sc.nodes.len();
    let (rgb, rays, ns) = render(Arc::new(sc), threads);
    let out = arg_value(&args, "--out").unwrap_or_default();
    if !has_flag(&args, "--dry") && !out.is_empty() && !write_ppm(&out, width, height, &rgb) {
        eprintln!("brt: failed to write {out}");
        std::process::exit(1);
    }
    eprintln!(
        "brt render_ns={ns} rays={rays} width={width} height={height} spp={spp} threads={threads} prims={prims} nodes={nodes} rss_kib={}",
        peak_rss_kib()
    );
}
