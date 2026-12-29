// Go peer of blood-raytracer. Same algorithm, scene file, RNG, BVH, and
// float64 path as the Blood original. Idiomatic Go, no hand SIMD.
package main

import (
	"fmt"
	"math"
	"os"
	"runtime/pprof"
	"strconv"
	"strings"
	"sync"
	"time"
)

const (
	pi   = 3.14159265358979323846
	tmin = 1e-4
	inf  = 1e30
)

type vec3 struct{ x, y, z float64 }

func (a vec3) add(b vec3) vec3     { return vec3{a.x + b.x, a.y + b.y, a.z + b.z} }
func (a vec3) sub(b vec3) vec3     { return vec3{a.x - b.x, a.y - b.y, a.z - b.z} }
func (a vec3) neg() vec3           { return vec3{-a.x, -a.y, -a.z} }
func (a vec3) mul(b vec3) vec3     { return vec3{a.x * b.x, a.y * b.y, a.z * b.z} }
func (a vec3) scale(s float64) vec3 { return vec3{a.x * s, a.y * s, a.z * s} }
func (a vec3) div(s float64) vec3  { return vec3{a.x / s, a.y / s, a.z / s} }
func (a vec3) dot(b vec3) float64  { return a.x*b.x + a.y*b.y + a.z*b.z }
func (a vec3) cross(b vec3) vec3 {
	return vec3{a.y*b.z - a.z*b.y, a.z*b.x - a.x*b.z, a.x*b.y - a.y*b.x}
}
func (a vec3) len2() float64 { return a.dot(a) }
func (a vec3) len() float64  { return math.Sqrt(a.len2()) }
func (a vec3) unit() vec3 {
	n := a.len()
	if n > 0 {
		return a.div(n)
	}
	return vec3{}
}

func lerp(a, b vec3, t float64) vec3 { return a.scale(1 - t).add(b.scale(t)) }
func reflect(v, n vec3) vec3         { return v.sub(n.scale(2 * v.dot(n))) }
func clamp01(x float64) float64 {
	if x < 0 {
		return 0
	}
	if x > 1 {
		return 1
	}
	return x
}

type ray struct{ o, d vec3 }

func (r ray) at(t float64) vec3 { return r.o.add(r.d.scale(t)) }

type rng struct{ s uint64 }

func (g *rng) nextU64() uint64 {
	x := g.s
	x ^= x >> 12
	x ^= x << 25
	x ^= x >> 27
	g.s = x
	return x * 0x2545F4914F6CDD1D
}
func (g *rng) next() float64 { return float64(g.nextU64()>>11) * (1.0 / 9007199254740992.0) }

func splitmix64(z uint64) uint64 {
	z = z + 0x9E3779B97F4A7C15
	z = (z ^ (z >> 30)) * 0xBF58476D1CE4E5B9
	z = (z ^ (z >> 27)) * 0x94D049BB133111EB
	return z ^ (z >> 31)
}

func seedPixel(scene uint64, x, y, sample uint32) rng {
	z := scene
	z ^= uint64(x) * 0x9E3779B97F4A7C15
	z ^= uint64(y) * 0xC2B2AE3D27D4EB4F
	z ^= uint64(sample) * 0x165667B19E3779F9
	s := splitmix64(z)
	if s == 0 {
		s = 0x9E3779B97F4A7C15
	}
	return rng{s}
}

func randomUnit(g *rng) vec3 {
	z := g.next()*2 - 1
	a := g.next() * (2 * pi)
	r := math.Sqrt(math.Max(0, 1-z*z))
	s, c := math.Sincos(a)
	return vec3{r * c, r * s, z}
}
func randomInDisk(g *rng) vec3 {
	r := math.Sqrt(g.next())
	a := g.next() * (2 * pi)
	s, c := math.Sincos(a)
	return vec3{r * c, r * s, 0}
}
func cosineDir(n vec3, g *rng) vec3 {
	r1, r2 := g.next(), g.next()
	phi := 2 * pi * r1
	s, c := math.Sincos(phi)
	x := c * math.Sqrt(r2)
	y := s * math.Sqrt(r2)
	z := math.Sqrt(math.Max(0, 1-r2))
	w := n.unit()
	helper := vec3{1, 0, 0}
	if math.Abs(w.x) > 0.9 {
		helper = vec3{0, 1, 0}
	}
	v := w.cross(helper).unit()
	u := v.cross(w)
	return u.scale(x).add(v.scale(y)).add(w.scale(z)).unit()
}

const (
	matLambert = iota
	matMetal
	matGlass
	matLight
	matChecker
)
const (
	primSphere = iota
	primQuad
)

type mat struct {
	kind int
	a, b vec3
	p    float64
}
type prim struct {
	kind    int
	a, b, c vec3
	mat     mat
}
type aabb struct{ mn, mx vec3 }

func aabbEmpty() aabb { return aabb{vec3{inf, inf, inf}, vec3{-inf, -inf, -inf}} }
func (b *aabb) expandPt(p vec3) {
	b.mn = vec3{math.Min(b.mn.x, p.x), math.Min(b.mn.y, p.y), math.Min(b.mn.z, p.z)}
	b.mx = vec3{math.Max(b.mx.x, p.x), math.Max(b.mx.y, p.y), math.Max(b.mx.z, p.z)}
}
func (b *aabb) expand(o aabb) { b.expandPt(o.mn); b.expandPt(o.mx) }
func (b aabb) centroid() vec3 { return b.mn.add(b.mx).scale(0.5) }

func primBounds(p prim) aabb {
	b := aabbEmpty()
	if p.kind == primSphere {
		r := vec3{p.b.x, p.b.x, p.b.x}
		b.expandPt(p.a.sub(r))
		b.expandPt(p.a.add(r))
	} else {
		b.expandPt(p.a)
		b.expandPt(p.a.add(p.b))
		b.expandPt(p.a.add(p.c))
		b.expandPt(p.a.add(p.b).add(p.c))
	}
	pad := 1e-4
	if b.mx.x-b.mn.x < pad {
		b.mn.x -= pad
		b.mx.x += pad
	}
	if b.mx.y-b.mn.y < pad {
		b.mn.y -= pad
		b.mx.y += pad
	}
	if b.mx.z-b.mn.z < pad {
		b.mn.z -= pad
		b.mx.z += pad
	}
	return b
}

func aabbHit(b *aabb, r *ray, tmin, tmax float64) bool {
	inv := 1.0 / r.d.x
	t0 := (b.mn.x - r.o.x) * inv
	t1 := (b.mx.x - r.o.x) * inv
	if inv < 0 {
		t0, t1 = t1, t0
	}
	if t0 > tmin {
		tmin = t0
	}
	if t1 < tmax {
		tmax = t1
	}
	if tmax <= tmin {
		return false
	}
	inv = 1.0 / r.d.y
	t0 = (b.mn.y - r.o.y) * inv
	t1 = (b.mx.y - r.o.y) * inv
	if inv < 0 {
		t0, t1 = t1, t0
	}
	if t0 > tmin {
		tmin = t0
	}
	if t1 < tmax {
		tmax = t1
	}
	if tmax <= tmin {
		return false
	}
	inv = 1.0 / r.d.z
	t0 = (b.mn.z - r.o.z) * inv
	t1 = (b.mx.z - r.o.z) * inv
	if inv < 0 {
		t0, t1 = t1, t0
	}
	if t0 > tmin {
		tmin = t0
	}
	if t1 < tmax {
		tmax = t1
	}
	return tmax > tmin
}

type hit struct {
	t      float64
	p, n   vec3
	mat    mat
	ok     bool
}

func sphereHit(p *prim, r *ray, tmin, tmax float64) hit {
	oc := r.o.sub(p.a)
	a := r.d.len2()
	halfB := oc.dot(r.d)
	c := oc.len2() - p.b.x*p.b.x
	disc := halfB*halfB - a*c
	if disc < 0 {
		return hit{}
	}
	s := math.Sqrt(disc)
	t := (-halfB - s) / a
	if t < tmin || t > tmax {
		t = (-halfB + s) / a
		if t < tmin || t > tmax {
			return hit{}
		}
	}
	hp := r.at(t)
	out := hp.sub(p.a).div(p.b.x)
	front := r.d.dot(out) < 0
	n := out
	if !front {
		n = out.neg()
	}
	return hit{t: t, p: hp, n: n, mat: p.mat, ok: true}
}

func quadHit(p *prim, r *ray, tmin, tmax float64) hit {
	n := p.b.cross(p.c)
	if n.len2() == 0 {
		return hit{}
	}
	denom := n.dot(r.d)
	if denom == 0 {
		return hit{}
	}
	t := n.dot(p.a.sub(r.o)) / denom
	if t < tmin || t > tmax {
		return hit{}
	}
	w := r.at(t).sub(p.a)
	d00, d01, d11 := p.b.dot(p.b), p.b.dot(p.c), p.c.dot(p.c)
	d20, d21 := w.dot(p.b), w.dot(p.c)
	inv := 1.0 / (d00*d11 - d01*d01)
	aa := (d11*d20 - d01*d21) * inv
	bb := (d00*d21 - d01*d20) * inv
	if aa < 0 || bb < 0 || aa > 1 || bb > 1 {
		return hit{}
	}
	out := n.unit()
	front := r.d.dot(out) < 0
	nn := out
	if !front {
		nn = out.neg()
	}
	return hit{t: t, p: r.at(t), n: nn, mat: p.mat, ok: true}
}

func primHit(p *prim, r *ray, tmin, tmax float64) hit {
	if p.kind == primSphere {
		return sphereHit(p, r, tmin, tmax)
	}
	return quadHit(p, r, tmin, tmax)
}

type bvhNode struct {
	box          aabb
	left, right  uint32
	start, count uint32
}

type scene struct {
	prims                    []prim
	order                    []uint32
	nodes                    []bvhNode
	lights                   []uint32
	zenith, horizon          vec3
	lookfrom, lookat, vup    vec3
	vfov, aperture, focus    float64
	exposure                 float64
	width, height, spp, maxD uint32
	seed                     uint64
}

func bvhBuild(sc *scene, lo, hi uint32) uint32 {
	var box, cb aabb = aabbEmpty(), aabbEmpty()
	for i := lo; i < hi; i++ {
		pb := primBounds(sc.prims[sc.order[i]])
		box.expand(pb)
		cb.expandPt(pb.centroid())
	}
	n := hi - lo
	id := uint32(len(sc.nodes))
	sc.nodes = append(sc.nodes, bvhNode{box: box})
	if n <= 2 {
		sc.nodes[id].start = lo
		sc.nodes[id].count = n
		return id
	}
	ext := cb.mx.sub(cb.mn)
	axis := 0
	if ext.y > ext.x && ext.y >= ext.z {
		axis = 1
	} else if ext.z > ext.x && ext.z >= ext.y {
		axis = 2
	}
	ord := sc.order[lo:hi]
	less := func(ia, ib uint32) bool {
		ca := primBounds(sc.prims[ia]).centroid()
		cb2 := primBounds(sc.prims[ib]).centroid()
		var a, b float64
		switch axis {
		case 0:
			a, b = ca.x, cb2.x
		case 1:
			a, b = ca.y, cb2.y
		default:
			a, b = ca.z, cb2.z
		}
		if a < b {
			return true
		}
		if a > b {
			return false
		}
		return ia < ib
	}
	// insertion sort to match a total order (std::sort with unique keys)
	for i := 1; i < len(ord); i++ {
		v := ord[i]
		j := i
		for j > 0 && less(v, ord[j-1]) {
			ord[j] = ord[j-1]
			j--
		}
		ord[j] = v
	}
	mid := lo + n/2
	L := bvhBuild(sc, lo, mid)
	R := bvhBuild(sc, mid, hi)
	sc.nodes[id].left = L
	sc.nodes[id].right = R
	sc.nodes[id].count = 0
	return id
}

func buildBVH(sc *scene) {
	sc.order = make([]uint32, len(sc.prims))
	sc.lights = sc.lights[:0]
	for i := range sc.prims {
		sc.order[i] = uint32(i)
		if sc.prims[i].mat.kind == matLight && sc.prims[i].kind == primQuad {
			sc.lights = append(sc.lights, uint32(i))
		}
	}
	sc.nodes = sc.nodes[:0]
	if len(sc.prims) > 0 {
		bvhBuild(sc, 0, uint32(len(sc.prims)))
	}
}

func bvhHit(sc *scene, r ray, tmin, tmax float64) hit {
	if len(sc.nodes) == 0 {
		return hit{}
	}
	var best hit
	var stack [64]uint32
	sp := 0
	stack[sp] = 0
	sp++
	nodes := sc.nodes
	prims := sc.prims
	order := sc.order
	rp := &r
	for sp > 0 {
		sp--
		node := &nodes[stack[sp]]
		if !aabbHit(&node.box, rp, tmin, tmax) {
			continue
		}
		if node.count > 0 {
			end := node.start + node.count
			for i := node.start; i < end; i++ {
				tmp := primHit(&prims[order[i]], rp, tmin, tmax)
				if tmp.ok {
					tmax = tmp.t
					best = tmp
				}
			}
		} else if sp < 62 {
			stack[sp] = node.left
			sp++
			stack[sp] = node.right
			sp++
		}
	}
	return best
}

func albedoAt(h hit) vec3 {
	if h.mat.kind != matChecker {
		return h.mat.a
	}
	s := h.mat.p
	ix := int64(math.Floor(h.p.x * s))
	iz := int64(math.Floor(h.p.z * s))
	if (ix+iz)&1 == 0 {
		return h.mat.a
	}
	return h.mat.b
}

func refract(uv, n vec3, eta float64) vec3 {
	cos := math.Min(uv.neg().dot(n), 1)
	perp := uv.add(n.scale(cos)).scale(eta)
	para := n.scale(-math.Sqrt(math.Abs(1 - perp.len2())))
	return perp.add(para)
}
func schlick(cos, eta float64) float64 {
	r0 := (1 - eta) / (1 + eta)
	r0 *= r0
	x := 1 - cos
	x2 := x * x
	return r0 + (1-r0)*x2*x2*x
}

func skyColor(sc *scene, d vec3) vec3 {
	if sc.zenith == (vec3{}) && sc.horizon == (vec3{}) {
		return vec3{}
	}
	u := d.unit()
	return lerp(sc.horizon, sc.zenith, 0.5*(u.y+1))
}

func sampleLights(sc *scene, h hit, n, alb vec3, g *rng, rays *uint64) vec3 {
	if len(sc.lights) == 0 {
		return vec3{}
	}
	nL := uint32(len(sc.lights))
	li := uint32(g.next() * float64(nL))
	if li >= nL {
		li = nL - 1
	}
	lp := &sc.prims[sc.lights[li]]
	su, sv := g.next(), g.next()
	point := lp.a.add(lp.b.scale(su)).add(lp.c.scale(sv))
	to := point.sub(h.p)
	dist2 := to.len2()
	if dist2 <= 1e-12 {
		return vec3{}
	}
	dist := math.Sqrt(dist2)
	ldir := to.div(dist)
	cosS := n.dot(ldir)
	ln := lp.b.cross(lp.c)
	area := ln.len()
	if area <= 0 || cosS <= 0 {
		return vec3{}
	}
	ln = ln.div(area)
	cosL := math.Abs(ln.dot(ldir.neg()))
	if cosL <= 0 {
		return vec3{}
	}
	*rays++
	if bvhHit(sc, ray{h.p, ldir}, tmin, dist-tmin).ok {
		return vec3{}
	}
	pdf := 1.0 / float64(nL)
	w := (cosS * cosL * area) / (pi * dist2 * pdf)
	return alb.mul(lp.mat.a).scale(w)
}

func tracePath(sc *scene, r ray, g *rng) (vec3, uint64) {
	through := vec3{1, 1, 1}
	acc := vec3{}
	var rays uint64
	specular := true
	for bounce := uint32(0); bounce < sc.maxD; bounce++ {
		rays++
		h := bvhHit(sc, r, tmin, inf)
		if !h.ok {
			acc = acc.add(through.mul(skyColor(sc, r.d)))
			break
		}
		if h.mat.kind == matLight {
			if specular {
				acc = acc.add(through.mul(h.mat.a))
			}
			break
		}
		if bounce+1 == sc.maxD {
			break
		}
		n := h.n.unit()
		if h.mat.kind == matLambert || h.mat.kind == matChecker {
			alb := albedoAt(h)
			acc = acc.add(through.mul(sampleLights(sc, h, n, alb, g, &rays)))
			dir := cosineDir(n, g)
			through = through.mul(alb)
			r = ray{h.p, dir}
			specular = false
		} else if h.mat.kind == matMetal {
			ud := r.d.unit()
			refl := reflect(ud, n)
			if h.mat.p > 0 {
				refl = refl.add(randomUnit(g).scale(h.mat.p))
			}
			refl = refl.unit()
			if refl.dot(n) <= 0 {
				break
			}
			through = through.mul(h.mat.a)
			r = ray{h.p, refl}
			specular = true
		} else {
			ud := r.d.unit()
			front := ud.dot(n) < 0
			out := n
			if !front {
				out = n.neg()
			}
			eta := h.mat.p
			if front {
				eta = 1 / h.mat.p
			}
			cos := math.Min(ud.neg().dot(out), 1)
			sin := math.Sqrt(math.Max(0, 1-cos*cos))
			cannot := eta*sin > 1
			var dir vec3
			if cannot || g.next() < schlick(cos, eta) {
				dir = reflect(ud, out)
			} else {
				dir = refract(ud, out, eta)
			}
			r = ray{h.p, dir}
			specular = true
		}
	}
	return acc, rays
}

type camera struct {
	from, u, v, w          vec3
	vpW, vpH, focus, lens float64
}

func makeCamera(sc *scene) camera {
	from := sc.lookfrom
	w := from.sub(sc.lookat).unit()
	u := sc.vup.cross(w).unit()
	v := w.cross(u)
	focus := sc.focus
	if focus <= 0 {
		focus = from.sub(sc.lookat).len()
	}
	h := math.Tan(sc.vfov * pi / 180 * 0.5)
	vpH := 2 * h * focus
	return camera{from, u, v, w, vpH * (float64(sc.width) / float64(sc.height)), vpH, focus, sc.aperture * 0.5}
}

func cameraRay(c camera, sc *scene, x, y float64, g *rng) ray {
	uPx := (x + g.next()) / float64(sc.width)
	vPx := 1 - (y+g.next())/float64(sc.height)
	ou := (uPx - 0.5) * c.vpW
	ov := (vPx - 0.5) * c.vpH
	lens := vec3{}
	if c.lens > 0 {
		d := randomInDisk(g)
		lens = c.u.scale(d.x * c.lens).add(c.v.scale(d.y * c.lens))
	}
	orig := c.from.add(lens)
	target := c.from.sub(c.w.scale(c.focus)).add(c.u.scale(ou)).add(c.v.scale(ov))
	return ray{orig, target.sub(orig)}
}

func aces(x float64) float64 {
	a, b, c, d, e := 2.51, 0.03, 2.43, 0.59, 0.14
	x = x * (a*x + b) / (x*(c*x+d) + e)
	return clamp01(x)
}
func toByte(x float64) uint8 {
	if x != x {
		x = 0
	}
	x = aces(x)
	x = math.Pow(x, 1.0/2.2)
	v := int(math.Floor(x*255 + 0.5))
	if v < 0 {
		v = 0
	}
	if v > 255 {
		v = 255
	}
	return uint8(v)
}

func renderRows(sc *scene, cam camera, y0, y1 uint32, rgb []byte) uint64 {
	var rays uint64
	for y := y0; y < y1; y++ {
		for x := uint32(0); x < sc.width; x++ {
			acc := vec3{}
			var pr uint64
			for s := uint32(0); s < sc.spp; s++ {
				g := seedPixel(sc.seed, x, y, s)
				r := cameraRay(cam, sc, float64(x), float64(y), &g)
				col, tr := tracePath(sc, r, &g)
				acc = acc.add(col)
				pr += tr
			}
			acc = acc.scale(sc.exposure / float64(sc.spp))
			i := (int(y)*int(sc.width) + int(x)) * 3
			rgb[i] = toByte(acc.x)
			rgb[i+1] = toByte(acc.y)
			rgb[i+2] = toByte(acc.z)
			rays += pr
		}
	}
	return rays
}

func render(sc *scene, threads int) ([]byte, uint64, uint64) {
	rgb := make([]byte, int(sc.width)*int(sc.height)*3)
	cam := makeCamera(sc)
	t0 := time.Now()
	var rays uint64
	if threads <= 1 {
		rays = renderRows(sc, cam, 0, sc.height, rgb)
	} else {
		chunk := (int(sc.height) + threads - 1) / threads
		var wg sync.WaitGroup
		var mu sync.Mutex
		for t := 0; t < threads; t++ {
			y0 := uint32(t * chunk)
			y1 := y0 + uint32(chunk)
			if y1 > sc.height {
				y1 = sc.height
			}
			if y0 >= y1 {
				continue
			}
			wg.Add(1)
			go func(y0, y1 uint32) {
				defer wg.Done()
				r := renderRows(sc, cam, y0, y1, rgb)
				mu.Lock()
				rays += r
				mu.Unlock()
			}(y0, y1)
		}
		wg.Wait()
	}
	ns := uint64(time.Since(t0).Nanoseconds())
	return rgb, rays, ns
}

func tokenize(text string) []string {
	var tok []string
	cur := strings.Builder{}
	flush := func() {
		if cur.Len() > 0 {
			tok = append(tok, cur.String())
			cur.Reset()
		}
	}
	b := []byte(text)
	for i := 0; i < len(b); i++ {
		c := b[i]
		if c == '#' {
			flush()
			for i < len(b) && b[i] != '\n' {
				i++
			}
			continue
		}
		if c == ' ' || c == '\t' || c == '\n' || c == '\r' {
			flush()
		} else {
			cur.WriteByte(c)
		}
	}
	flush()
	return tok
}

func num(t []string, i int) float64 {
	if i >= len(t) {
		return 0
	}
	v, _ := strconv.ParseFloat(t[i], 64)
	return v
}

func parseMat(t []string, i *int) mat {
	k := "lambert"
	if *i < len(t) {
		k = t[*i]
		*i++
	}
	switch k {
	case "lambert":
		m := mat{kind: matLambert, a: vec3{num(t, *i), num(t, *i+1), num(t, *i+2)}}
		*i += 3
		return m
	case "metal":
		m := mat{kind: matMetal, a: vec3{num(t, *i), num(t, *i+1), num(t, *i+2)}, p: num(t, *i+3)}
		*i += 4
		return m
	case "glass":
		m := mat{kind: matGlass, a: vec3{1, 1, 1}, p: num(t, *i)}
		*i++
		return m
	case "light":
		m := mat{kind: matLight, a: vec3{num(t, *i), num(t, *i+1), num(t, *i+2)}}
		*i += 3
		return m
	case "checker":
		m := mat{kind: matChecker, a: vec3{num(t, *i), num(t, *i+1), num(t, *i+2)}, b: vec3{num(t, *i+3), num(t, *i+4), num(t, *i+5)}, p: num(t, *i+6)}
		*i += 7
		return m
	}
	return mat{kind: matLambert, a: vec3{0.8, 0.8, 0.8}}
}

func loadScene(path string) (*scene, error) {
	raw, err := os.ReadFile(path)
	if err != nil {
		return nil, err
	}
	t := tokenize(string(raw))
	if len(t) < 2 || t[0] != "brt" {
		return nil, fmt.Errorf("not a brt scene")
	}
	sc := &scene{vup: vec3{0, 1, 0}, vfov: 40, exposure: 1, width: 400, height: 225, spp: 8, maxD: 8, seed: 1}
	i := 2
	for i < len(t) {
		k := t[i]
		i++
		switch k {
		case "width":
			sc.width = uint32(num(t, i))
			i++
		case "height":
			sc.height = uint32(num(t, i))
			i++
		case "spp":
			sc.spp = uint32(num(t, i))
			i++
		case "max_depth":
			sc.maxD = uint32(num(t, i))
			i++
		case "seed":
			sc.seed = uint64(num(t, i))
			i++
		case "exposure":
			sc.exposure = num(t, i)
			i++
		case "camera":
			sc.lookfrom = vec3{num(t, i), num(t, i+1), num(t, i+2)}
			sc.lookat = vec3{num(t, i+3), num(t, i+4), num(t, i+5)}
			sc.vup = vec3{num(t, i+6), num(t, i+7), num(t, i+8)}
			sc.vfov = num(t, i+9)
			sc.aperture = num(t, i+10)
			sc.focus = num(t, i+11)
			i += 12
		case "sky":
			sc.zenith = vec3{num(t, i), num(t, i+1), num(t, i+2)}
			sc.horizon = vec3{num(t, i+3), num(t, i+4), num(t, i+5)}
			i += 6
		case "sphere":
			p := prim{kind: primSphere, a: vec3{num(t, i), num(t, i+1), num(t, i+2)}, b: vec3{num(t, i+3), 0, 0}}
			i += 4
			p.mat = parseMat(t, &i)
			sc.prims = append(sc.prims, p)
		case "quad":
			p := prim{kind: primQuad, a: vec3{num(t, i), num(t, i+1), num(t, i+2)}, b: vec3{num(t, i+3), num(t, i+4), num(t, i+5)}, c: vec3{num(t, i+6), num(t, i+7), num(t, i+8)}}
			i += 9
			p.mat = parseMat(t, &i)
			sc.prims = append(sc.prims, p)
		default:
			return nil, fmt.Errorf("unknown token %s", k)
		}
	}
	buildBVH(sc)
	return sc, nil
}

func argValue(args []string, name string) string {
	for i := 0; i+1 < len(args); i++ {
		if args[i] == name {
			return args[i+1]
		}
	}
	return ""
}
func hasFlag(args []string, name string) bool {
	for _, a := range args {
		if a == name {
			return true
		}
	}
	return false
}

func peakRSSKiB() uint64 {
	b, err := os.ReadFile("/proc/self/status")
	if err != nil {
		return 0
	}
	for _, line := range strings.Split(string(b), "\n") {
		if strings.HasPrefix(line, "VmHWM:") {
			f := strings.Fields(line)
			if len(f) >= 2 {
				v, _ := strconv.ParseUint(f[1], 10, 64)
				return v
			}
		}
	}
	return 0
}

func writePPM(path string, w, h uint32, rgb []byte) error {
	f, err := os.Create(path)
	if err != nil {
		return err
	}
	defer f.Close()
	if _, err := fmt.Fprintf(f, "P6\n%d %d\n255\n", w, h); err != nil {
		return err
	}
	_, err = f.Write(rgb)
	return err
}

func main() {
	if p := os.Getenv("BRT_CPUPROFILE"); p != "" {
		f, err := os.Create(p)
		if err != nil {
			fmt.Fprintf(os.Stderr, "brt: cpu profile: %v\n", err)
			os.Exit(1)
		}
		_ = pprof.StartCPUProfile(f)
		defer func() {
			pprof.StopCPUProfile()
			_ = f.Close()
		}()
	}
	args := os.Args
	if hasFlag(args, "--help") || hasFlag(args, "-h") || len(args) < 2 {
		fmt.Fprintln(os.Stderr, "usage: brt --scene FILE [--out FILE] [--width N] [--height N] [--spp N]")
		fmt.Fprintln(os.Stderr, "          [--threads N] [--seed N] [--max-depth N] [--exposure F] [--dry]")
		if hasFlag(args, "--help") || hasFlag(args, "-h") {
			os.Exit(0)
		}
		os.Exit(2)
	}
	path := argValue(args, "--scene")
	if path == "" {
		fmt.Fprintln(os.Stderr, "brt: --scene is required")
		os.Exit(2)
	}
	sc, err := loadScene(path)
	if err != nil {
		fmt.Fprintf(os.Stderr, "brt: failed to load %s\n", path)
		os.Exit(1)
	}
	if s := argValue(args, "--width"); s != "" {
		v, _ := strconv.Atoi(s)
		sc.width = uint32(v)
	}
	if s := argValue(args, "--height"); s != "" {
		v, _ := strconv.Atoi(s)
		sc.height = uint32(v)
	}
	if s := argValue(args, "--spp"); s != "" {
		v, _ := strconv.Atoi(s)
		sc.spp = uint32(v)
	}
	if s := argValue(args, "--max-depth"); s != "" {
		v, _ := strconv.Atoi(s)
		sc.maxD = uint32(v)
	}
	if s := argValue(args, "--seed"); s != "" {
		v, _ := strconv.ParseUint(s, 10, 64)
		sc.seed = v
	}
	if s := argValue(args, "--exposure"); s != "" {
		v, _ := strconv.ParseFloat(s, 64)
		sc.exposure = v
	}
	threads := 1
	if s := argValue(args, "--threads"); s != "" {
		threads, _ = strconv.Atoi(s)
	}
	if threads < 1 {
		threads = 1
	}
	rgb, rays, ns := render(sc, threads)
	out := argValue(args, "--out")
	if !hasFlag(args, "--dry") && out != "" {
		if err := writePPM(out, sc.width, sc.height, rgb); err != nil {
			fmt.Fprintf(os.Stderr, "brt: failed to write %s\n", out)
			os.Exit(1)
		}
	}
	fmt.Fprintf(os.Stderr, "brt render_ns=%d rays=%d width=%d height=%d spp=%d threads=%d prims=%d nodes=%d rss_kib=%d\n",
		ns, rays, sc.width, sc.height, sc.spp, threads, len(sc.prims), len(sc.nodes), peakRSSKiB())
}
