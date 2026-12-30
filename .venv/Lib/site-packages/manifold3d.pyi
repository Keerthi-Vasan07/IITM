"""Python binding for the Manifold library."""

from collections.abc import Callable, Sequence
import enum
from typing import Annotated, overload

import numpy
from numpy.typing import NDArray


import numpy as np
from typing import Literal, TypeVar, Union, Any

N = TypeVar('N', bound=int)
DoubleNx2 = np.ndarray[tuple[N, Literal[2]], np.dtype[np.double]]
Doublex2 = Union[np.ndarray[tuple[Literal[2]], np.dtype[np.double]], tuple[float, float], list[float]]
DoubleNx2Input = Union[DoubleNx2, Sequence[Doublex2]]
Doublex3 = Union[np.ndarray[tuple[Literal[3]], np.dtype[np.double]], tuple[float, float, float], list[float]]
Double2x3 = np.ndarray[tuple[Literal[2], Literal[3]], np.dtype[np.double]]
Double3x4 = np.ndarray[tuple[Literal[3], Literal[4]], np.dtype[np.double]]
DoubleNx3 = np.ndarray[tuple[N, Literal[3]], np.dtype[np.double]]
DoubleNx3Input = Union[DoubleNx3, Sequence[Doublex3]]
Intx3 = Union[np.ndarray[tuple[Literal[3]], np.dtype[np.integer]], tuple[int, int, int], list[int]]
IntNx3 = np.ndarray[tuple[N, Literal[3]], np.dtype[np.integer]]

MIN_RELATIVE_PRECISION: float = 1e-12

class CircularQuality:
    def __init__(self, segments: int = 0, min_angle: float = 10.0, min_edge_length: float = 1.0) -> None: ...

    @property
    def segments(self) -> int: ...

    @segments.setter
    def segments(self, arg: int, /) -> None: ...

    @property
    def min_angle(self) -> float: ...

    @min_angle.setter
    def min_angle(self, arg: float, /) -> None: ...

    @property
    def min_edge_length(self) -> float: ...

    @min_edge_length.setter
    def min_edge_length(self, arg: float, /) -> None: ...

    def segments_for(self, radius: float) -> int:
        """
        Returns the number of segments a circle of this radius gets with these
        settings. A minAngle or minEdgeLength that is not positive (or is NaN) uses
        the member default instead.
        :param radius: For a given radius of circle, determine how many segments
        there will be.
        """

    @staticmethod
    def for_divisions(divisions: int, degrees: float) -> CircularQuality:
        """
        Returns a quality that makes Manifold::Revolve() divide the given angle into
        exactly this many divisions. Like Revolve, it uses the angle's magnitude,
        clamped to 360 degrees. A revolve of more than 120 degrees needs at least two
        divisions, and of more than 240 degrees at least three, and a tiny angle
        cannot get more divisions than the largest int count allows. Past those
        limits it returns the closest count Revolve allows. A non-finite or zero
        angle, which Revolve rejects, gives the default quality.
        :param divisions: Number of divisions. Values below 1 are treated as 1.
        :param degrees: Angle Revolve will sweep.
        """

class ManifoldError(Exception):
    """
    Raised by a call that evaluates a Manifold with an error status. `code` holds the Error, and the message is str(code).
    """
    code: Error

class ManifoldCancelled(ManifoldError):
    """
    The ManifoldError raised when an ExecutionContext was cancelled. `code` is Error.Cancelled.
    """

def triangulate(polygons: Sequence[DoubleNx2Input], epsilon: float = -1, allow_convex: bool = True) -> IntNx3:
    """
    @brief Triangulates a set of &epsilon;-valid polygons. If the input is not
    &epsilon;-valid, the triangulation may overlap, but will always return a
    manifold result that matches the input edge directions.
    :param polygons: The set of polygons, wound CCW and representing multiple
    polygons and/or holes.
    :param epsilon: The value of &epsilon;, bounding the uncertainty of the
    input.
    :param allow_convex: If true (default), the triangulator will use a fast
    triangulation if the input is convex, falling back to ear-clipping if not.
    The triangle quality may be lower, so set to false to disable this
    optimization.
    @return std::vector<ivec3> The triangles, referencing the original
    polygon points in order.
    """

def version() -> tuple[int, int, int]:
    """
    Returns the version of the Manifold library.

    :return: Version as (major, minor, patch).
    """

class Manifold:
    """
    A solid, an oriented 2-manifold triangle mesh. A failed construction or operation gives a Manifold with an error status, which raises ManifoldError, with the status as `code`, once a call evaluates it. Calls that return a Manifold check their result, and queries such as to_mesh(), volume() and is_empty() check their inputs. Booleans, transforms, trim_by_plane() and with_context() never raise, and status() reads the error without raising. A cancelled ExecutionContext raises ManifoldCancelled from the calls that observe it. Empty input gives an empty result with no error.
    """

    @overload
    def __init__(self) -> None:
        """Construct an empty Manifold."""

    @overload
    def __init__(self, mesh: Mesh) -> None:
        """
        Convert a Mesh into a Manifold, retaining its properties and merging only
        the positions according to the merge vectors. Raises ManifoldError if the result is not an oriented 2-manifold.
        Triangles with a repeated vertex after merging are dropped. Other degenerate
        triangles are kept. Use remove_degenerates() to collapse them.
        All fields are read, making this structure suitable for a lossless round-trip
        of data from to_mesh. For multi-material input, use ReserveIDs to set a
        unique originalID for each material, and sort the materials into triangle
        runs.
        The result has relative precision float epsilon. Precision is
        not stored in the mesh, so use WithPrecision() to change it after ingest.
        The conversion runs in this constructor, so it cannot be cancelled or report
        progress. Use ExecutionContext.from_mesh for that.
        :param mesh: The input Mesh.
        """

    @overload
    def __init__(self, mesh: Mesh64) -> None:
        """
        Convert a Mesh64 into a Manifold, retaining its properties and merging only
        the positions according to the merge vectors. Raises ManifoldError if the result is not an oriented 2-manifold.
        Triangles with a repeated vertex after merging are dropped. Other degenerate
        triangles are kept. Use remove_degenerates() to collapse them.
        All fields are read, making this structure suitable for a lossless round-trip
        of data from to_mesh64. For multi-material input, use ReserveIDs to set a
        unique originalID for each material, and sort the materials into triangle
        runs.
        The result has relative precision MIN_RELATIVE_PRECISION. Precision is not
        stored in the mesh, so use WithPrecision() to change it after ingest.
        The conversion runs in this constructor, so it cannot be cancelled or report
        progress. Use ExecutionContext.from_mesh for that.
        :param mesh: The input Mesh64.
        """

    def __add__(self, arg: Manifold, /) -> Manifold:
        """Shorthand for Boolean Union."""

    def __sub__(self, arg: Manifold, /) -> Manifold:
        """Shorthand for Boolean Difference."""

    def __xor__(self, arg: Manifold, /) -> Manifold:
        """Shorthand for Boolean Intersection."""

    def hull(self) -> Manifold:
        """Compute the convex hull of this manifold."""

    @staticmethod
    def batch_hull(manifolds: Sequence[Manifold]) -> Manifold:
        """
        Compute the convex hull enveloping a set of manifolds. If the input list
        is empty (or all input manifolds are empty), returns a default-constructed
        Manifold with no attached ExecutionContext (no source operand to inherit
        from).
        The result uses the smallest relative precision among the non-empty inputs.
        :param manifolds: A vector of manifolds over which to compute a convex hull.
        """

    @staticmethod
    def hull_points(points: DoubleNx3Input) -> Manifold:
        """
        Compute the convex hull of a set of points. If the given points are fewer
        than 4, or they are all coplanar, an empty Manifold will be returned. A
        non-finite point gives NonFiniteVertex.
        :param points: A vector of 3-dimensional points over which to compute a
        convex hull.
        """

    def transform(self, m: Double3x4) -> Manifold:
        """
        Transform this Manifold in space. The first three columns form a 3x3 matrix
        transform and the last is a translation vector. This operation can be
        chained. Transforms are combined and applied lazily.
        :param m: The affine transform matrix to apply to all the vertices.
        """

    def translate(self, v: Doublex3) -> Manifold:
        """
        Move this Manifold in space. This operation can be chained. Transforms are
        combined and applied lazily.
        :param v: The vector to add to every vertex.
        """

    @overload
    def scale(self, v: Doublex3) -> Manifold:
        """
        Scale this Manifold in space. This operation can be chained. Transforms are
        combined and applied lazily.
        :param v: The vector to multiply every vertex by per component.
        """

    @overload
    def scale(self, s: float) -> Manifold:
        """
        Scale this Manifold in space. This operation can be chained. Transforms are combined and applied lazily.

        :param s: The scalar to multiply every vertex by component.
        """

    def mirror(self, normal: Doublex3) -> Manifold:
        """
        Mirror this Manifold over the plane described by the unit form of the given
        normal vector. A zero normal, or one with a non-finite component, gives
        InvalidConstruction unless this Manifold already has an error. This operation
        can be chained. Transforms are combined and applied lazily.
        :param normal: The normal vector of the plane to be mirrored over
        """

    def rotate(self, degrees: Doublex3) -> Manifold:
        """
        Applies an Euler angle rotation to the manifold, This operation can be
        chained. Transforms are combined and applied lazily.
        We use degrees so that we can minimize rounding error, and eliminate it
        completely for any multiples of 90 degrees. Additionally, more efficient code
        paths are used to update the manifold when the transforms only rotate by
        multiples of 90 degrees.
        From the reference frame of the model being rotated, rotations are applied in
        *z-y'-x"* order. That is yaw first, then pitch and finally roll.
        From the global reference frame, a model will be rotated in *x-y-z* order.
        That is about the global X axis, then global Y axis, and finally global Z.
        :param degrees: [X, Y, Z] rotation in degrees.
        """

    def warp(self, warp_func: Callable[[Doublex3], Doublex3]) -> Manifold:
        """
        This function does not change the topology, but allows the vertices to be
        moved according to any arbitrary input function. It is easy to create a
        function that warps a geometrically valid object into one which overlaps, but
        that is not checked here, so it is up to the user to choose their function
        with discretion.
        :param warp_func: A function that takes the original vertex position and
        return the new position.
        """

    def warp_batch(self, warp_func: Callable[[DoubleNx3], object]) -> Manifold:
        """
        Same as Manifold::warp but calls warpFunc with
        an ndarray[n, 3] instead of processing only one vertex at a time.
        :param warp_func: A function that takes multiple vertex positions as an
        ndarray[n, 3] and returns the new vertex positions. The result should have the
        same shape as the input.
        """

    def set_properties(self, num_prop: int, prop_func: Callable[[Doublex3, Annotated[NDArray[numpy.float64], dict(order='C', writable=False)]], object]) -> Manifold:
        """
        Create a new copy of this manifold with updated vertex properties by
        supplying a function that takes the existing position and properties as
        input. You may specify any number of output properties, allowing creation and
        removal of channels.
        Any normals recording set by calculate_normals() is preserved if
        num_prop is at least 3, and dropped otherwise. If the new properties
        overwrite slot 0..2 with non-normal data, the recording becomes stale. Call
        calculate_normals() again to reset.
        :param num_prop: The new number of properties per vertex.
        :param prop_func: A function that takes the vertex position and an ndarray
        of its old properties, and returns its new properties as an array or list of
        length num_prop. Any other length raises an error.
        """

    def calculate_curvature(self, gaussian_idx: int, mean_idx: int) -> Manifold:
        """
        Curvature is the inverse of the radius of curvature, and signed such that
        positive is convex and negative is concave. There are two orthogonal
        principal curvatures at any point on a manifold, with one maximum and the
        other minimum. Gaussian curvature is their product, while mean
        curvature is their sum. This approximates them for every vertex and assigns
        them as vertex properties on the given channels.
        :param gaussian_idx: The property channel index in which to store the Gaussian
        curvature. An index < 0 will be ignored (stores nothing). The property set
        will be automatically expanded to include the channel index specified.
        :param mean_idx: The property channel index in which to store the mean
        curvature. An index < 0 will be ignored (stores nothing). The property set
        will be automatically expanded to include the channel index specified.
        """

    def min_gap(self, other: Manifold, search_length: float) -> float:
        """
        Returns the minimum gap between two manifolds. Returns a double between
        0 and search_length.
        :param other: The other manifold to compute the minimum gap to.
        :param search_length: The maximum distance to search for a minimum gap.
        """

    def ray_cast(self, origin: Doublex3, endpoint: Doublex3) -> list[RayHit]:
        """Cast a ray segment, returning all hits sorted by distance."""

    def winding_number(self, points: DoubleNx3Input) -> list[int]:
        """
        Returns the winding number of this manifold around each of the given points. 0 means outside, non-zero means inside.
        """

    def calculate_normals(self, min_sharp_angle: float = 52.5) -> Manifold:
        """
        Fills in vertex properties for normal vectors, calculated from the mesh
        geometry.
        Normals are stored in the first three extra property channels (Mesh
        channels 3, 4, 5). The Manifold records them per mesh ID so subsequent
        `to_mesh()` and `to_mesh64()` return world-frame normals and mark each
        output run via runFlags bit 1.
        Normals written with `SetProperties()` are not recorded. Call this method on
        every operand before a transform when those values must follow the geometry.
        :param min_sharp_angle: Any edges with angles greater than this value will
        remain sharp, getting different normal vector properties on each side of the
        edge. Default is 52.5 degrees. With a value of zero, the model is faceted
        and all normals match their triangle normals, but in this case it would be
        better not to calculate normals at all.
        """

    def smooth_by_normals(self) -> Manifold:
        """
        Smooths out the Manifold by filling in the halfedgeTangent vectors. The
        geometry will remain unchanged until Refine, RefineToLength, or
        RefineToTolerance is called to interpolate the surface. This version uses the
        standard vertex normal properties to define the tangent vectors. Zero-length
        normals are considered missing and will defer to their neighboring normals
        instead. If all normals are missing, the vertex pseudonormal will be used.
        Fewer than three properties count as missing normals. Any vertex where
        multiple normals exist and don't agree will result in a sharp edge.
        """

    def refine(self, n: int) -> Manifold:
        """
        Increase the density of the mesh by splitting every edge into n pieces. For
        instance, with n = 2, each triangle will be split into 4 triangles. Quads
        will ignore their interior triangle bisector. These will all be coplanar (and
        will not be immediately collapsed) unless the Mesh/Manifold has
        halfedgeTangents specified (e.g. from SmoothByNormals()), in which
        case the new vertices will be moved to the interpolated surface according to
        their barycentric coordinates. Any normals recording set by
        `CalculateNormals()` is preserved; the new verts get linearly-interpolated
        normals, which are less precise than recomputed ones but still meaningful.
        :param n: The number of pieces to split every edge into. Must be > 1.
        """

    def refine_to_length(self, length: float) -> Manifold:
        """
        Increase the density of the mesh by splitting each edge into pieces of
        roughly the input length. Interior verts are added to keep the rest of the
        triangulation edges also of roughly the same length. If halfedgeTangents are
        present (e.g. from SmoothByNormals()), the new vertices will be moved
        to the interpolated surface according to their barycentric coordinates. Quads
        will ignore their interior triangle bisector. Any normals recording set by
        `CalculateNormals()` is preserved; the new verts get linearly-interpolated
        normals, which are less precise than recomputed ones but still meaningful.
        :param length: The length that edges will be broken down to. Its sign is
        ignored, and zero or NaN is an error.
        """

    def refine_to_tolerance(self, tolerance: float) -> Manifold:
        """
        Increase the density of the mesh by splitting each edge into pieces such that
        any point on the resulting triangles is roughly within tolerance of the
        smoothly curved surface defined by the tangent vectors. This means tightly
        curving regions will be divided more finely than smoother regions. If
        halfedgeTangents are not present, the result will simply be a copy of the
        original. Quads will ignore their interior triangle bisector. Any normals
        recording set by `CalculateNormals()` is preserved; the new verts get
        linearly-interpolated normals.
        :param tolerance: The desired maximum distance between the faceted mesh
        produced and the exact smoothly curving surface. All vertices are exactly on
        the surface, within rounding error. Its sign is ignored, and zero or NaN is
        an error.
        """

    def to_mesh(self) -> Mesh:
        """
        Returns a Mesh that is designed
        to easily push into a renderer, including all interleaved vertex properties
        that may have been input. It also includes relations to all the input meshes
        that form a part of this result and the transforms applied to each.
        For each run that records normals (runFlags bit 1), the first three extra
        property channels contain world-frame normals. Non-original results
        normalize them for graphics output. Their run transforms are retained as
        metadata and must not be applied again to the normal channels.
        Unflagged values in those channels are ordinary properties. To have normals
        follow transforms, calculate them on every operand or import a Mesh with
        runFlags bit 1 set.
        """

    def to_mesh64(self) -> Mesh64:
        """
        Returns a Mesh64 that is designed
        to easily push into a renderer, including all interleaved vertex properties
        that may have been input. It also includes relations to all the input meshes
        that form a part of this result and the transforms applied to each.
        For each run that records normals (runFlags bit 1), the first three extra
        property channels contain world-frame normals. Non-original results
        normalize them for graphics output. Their run transforms are retained as
        metadata and must not be applied again to the normal channels.
        Unflagged values in those channels are ordinary properties. To have normals
        follow transforms, calculate them on every operand or import a Mesh with
        runFlags bit 1 set.
        """

    def num_vert(self) -> int:
        """The number of vertices in the Manifold."""

    def num_edge(self) -> int:
        """The number of edges in the Manifold."""

    def num_tri(self) -> int:
        """The number of triangles in the Manifold."""

    def num_prop(self) -> int:
        """The number of properties per vertex in the Manifold."""

    def num_prop_vert(self) -> int:
        """
        The number of property vertices in the Manifold. This will always be >=
        NumVert, as some physical vertices may be duplicated to account for different
        properties on different neighboring triangles.
        """

    def genus(self) -> int:
        """
        The genus is a topological property of the manifold, representing the number
        of "handles". A sphere is 0, torus 1, etc. It is only meaningful for a single
        mesh, so it is best to call Decompose() first.
        """

    def volume(self) -> float:
        """
        Returns the volume of the manifold. Negative volume is considered a class of
        overlapped geometry and should be avoided as much as self-intersection.
        """

    def surface_area(self) -> float:
        """Returns the surface area of the manifold."""

    def original_id(self) -> int:
        """
        If this mesh is an original, this returns its meshID that can be referenced
        by product manifolds' MeshRelation. If this manifold is a product, this
        returns -1. The ID 0 is special, indicating this ID is not unique to this
        object. ID 0 is the default, allowing maximum simplification of coplanar
        faces.
        """

    def simplify(self, tolerance: float = 0) -> Manifold:
        """
        Return a simplified copy of the manifold. The tolerance controls the local
        error when collapsing edges, measured relative to nearby face planes.
        Simplification tends to remove features thinner than the tolerance.
        :param tolerance: Simplification tolerance, lower-bounded by the manifold's
        epsilon. NaN is treated as 0.
        """

    def remove_degenerates(self) -> Manifold:
        """
        Returns a copy of the manifold with all degenerate triangles removed, as well
        as collapsing coplanar edges that are not important boundaries.
        """

    def as_original(self, id: int = -1) -> Manifold:
        """
        This removes all relations (originalID, faceID, transform) to ancestor meshes
        and this new Manifold is marked an original. It also recreates faces
        - these don't get joined at boundaries where originalID changes, so the
        reset may allow triangles of flat faces to be further collapsed with
        remove_degenerates().
        If only some of the input recorded normals, the result keeps two runs with
        this ID, one for the triangles with normals and one for the rest.
        :param id: The ID to assign to this manifold. If negative (the default), a new
        ID is assigned. Use zero to match all default-constructed manifolds, thus not
        keeping track of the joints between input manifolds.
        """

    def is_empty(self) -> bool:
        """
        Does the Manifold have any triangles? Raises ManifoldError for a Manifold
        with an error status, since it is invalid rather than empty.
        """

    def decompose(self) -> list[Manifold]:
        """
        This operation returns a vector of topologically disconnected Manifolds,
        keeping enclosed negative-volume shells with their enclosing
        positive-volume shell. If everything is connected, the vector is length
        one, containing a copy of the original.
        """

    def split(self, cutter: Manifold) -> tuple[Manifold, Manifold]:
        """
        Split cuts this manifold in two using the cutter manifold. The first result
        is the intersection, second is the difference. This is more efficient than
        doing them separately.
        :param cutter:
        """

    def split_by_plane(self, normal: Doublex3, origin_offset: float) -> tuple[Manifold, Manifold]:
        """
        Convenient version of Split() for a half-space. An error on this Manifold
        goes to both results. Otherwise a zero normal, a normal with a non-finite
        component, or a non-finite offset gives InvalidConstruction, even for an
        empty input.
        :param normal: This vector is normal to the cutting plane and its length does
        not matter. The first result is in the direction of this vector, the second
        result is on the opposite side.
        :param origin_offset: The distance of the plane from the origin in the
        direction of the normal vector.
        """

    def trim_by_plane(self, normal: Doublex3, origin_offset: float) -> Manifold:
        """
        Identical to SplitByPlane(), but calculating and returning only the first
        result.
        :param normal: This vector is normal to the cutting plane and its length does
        not matter. The result is in the direction of this vector from the plane.
        :param origin_offset: The distance of the plane from the origin in the
        direction of the normal vector.
        """

    def minkowski_sum(self, other: Manifold) -> Manifold:
        """
        Compute the minkowski sum of this manifold with another.
        This corresponds to the morphological dilation of the manifold.
        @note Performance is best when using convex objects. For non-convex inputs,
        performance scales with the product of face counts, so keep face counts low.
        :param other: The other manifold to minkowski sum to this one.
        """

    def minkowski_difference(self, other: Manifold) -> Manifold:
        """
        Subtract the sweep of the other manifold across this manifold's surface.
        This corresponds to the morphological erosion of the manifold.
        @note Performance is best when using convex objects. For non-convex inputs,
        performance scales with the product of face counts, so keep face counts low.
        :param other: The other manifold to minkowski subtract from this one.
        """

    def slice(self, height: float = 0.0) -> CrossSection:
        """
        Returns the cross section of this object parallel to the X-Y plane at the
        specified Z height, defaulting to zero. Using a height equal to the bottom of
        the bounding box will return the bottom faces, while using a height equal to
        the top of the bounding box will return empty.
        """

    def project(self) -> CrossSection:
        """
        Returns a CrossSection of the projected outline of this object onto the X-Y plane. The outline polygons are combined with the positive fill rule.
        """

    def status(self) -> Error:
        """
        Returns the error status of this Manifold without raising. Calls that
        evaluate a Manifold with an error raise ManifoldError instead, so this is
        the way to check a lazy result, such as a Boolean or a transform. An error
        carries on through lazy operations like NaN propagation, so it doesn't get
        mysteriously lost. Every error leaves an empty Manifold. Empty Manifolds
        may still show NoError: empty input gives empty output with no error, as
        does the intersection of non-overlapping meshes.
        """

    def with_context(self, ctx: ExecutionContext) -> Manifold:
        """
        Returns a copy of this Manifold with the given ExecutionContext attached.
        The attachment is consumed by the eager ops on the result (Status,
        WithPrecision, GetPrecision, the Refine family, Hull, MinkowskiSum /
        MinkowskiDifference). Every other op
        that returns a Manifold produces a result with no attached ctx. A raw copy
        preserves the attachment. See ExecutionContext in common.h for the full
        model.
        """

    def with_precision(self, rel_precision: float) -> Manifold:
        """
        Evaluates this Manifold and returns it with the given relative precision,
        which defines what counts as coplanar or degenerate. The geometry is not
        recomputed: the precision applies only to later operations. Booleans and
        other operations on several Manifolds use the smallest precision among their
        non-empty inputs.
        :param rel_precision: The relative precision. 0, negative values, NaN and
        infinity give float epsilon, even for a Manifold made from
        Mesh64. Positive values below
        MIN_RELATIVE_PRECISION are raised to it, so pass MIN_RELATIVE_PRECISION for the
        finest.
        """

    def get_precision(self) -> float:
        """
        Returns the relative precision of this Manifold. A Manifold made from
        Mesh or built by a factory such as Cube(), Extrude(), LevelSet() or Hull()
        of points has float epsilon. One made from Mesh64 or by
        ReadOBJ() has MIN_RELATIVE_PRECISION. WithPrecision() sets it, other
        operations on one Manifold keep it, and operations on several take the
        smallest among their non-empty inputs. An empty Boolean or Minkowski result
        takes the smallest among all its inputs.
        """

    def bounding_box(self) -> tuple:
        """
        Gets the manifold bounding box as a tuple (xmin, ymin, zmin, xmax, ymax, zmax).
        """

    @staticmethod
    def batch_boolean(manifolds: Sequence[Manifold], op: OpType) -> Manifold:
        """
        Perform the given boolean operation on a list of Manifolds. In case of
        Subtract, all Manifolds in the tail are differenced from the head. The
        empty-input case returns a default-constructed Manifold; the
        single-input case returns the input unchanged, without any attached
        ExecutionContext. The result's relative precision follows the same rule as
        Boolean().
        """

    @staticmethod
    def tetrahedron() -> Manifold:
        """
        Constructs a tetrahedron centered at the origin with one vertex at (1,1,1)
        and the rest at similarly symmetric points.
        """

    @staticmethod
    def cube(size: Doublex3 = (1.0, 1.0, 1.0), center: bool = False) -> Manifold:
        """
        Constructs a unit cube (edge lengths all one), by default in the first
        octant, touching the origin. If any dimensions in size are negative or
        non-finite, or if all are zero, ManifoldError with code InvalidConstruction is raised.
        :param size: The X, Y, and Z dimensions of the box.
        :param center: Set to true to shift the center to the origin.
        """

    @staticmethod
    def extrude(cross_section: CrossSection, height: float, n_divisions: int = 0, twist_degrees: float = 0.0, scale_top: Doublex2 = (1.0, 1.0)) -> Manifold:
        """
        Constructs a manifold from a set of polygons by extruding them along the
        Z-axis.
        Note that high twist_degrees with small n_divisions may cause
        self-intersection. This is not checked here and it is up to the user to
        choose the correct parameters.
        Contours with fewer than three vertices are ignored. If none remain, the
        result is an empty Manifold with no error. An invalid parameter or a
        non-finite vertex in a remaining contour raises ManifoldError with code InvalidConstruction.
        :param cross_section: A set of non-overlapping polygons to extrude.
        :param height: Z-extent of extrusion. Must be positive and finite.
        :param n_divisions: Number of extra copies of the cross-section to insert into
        the shape vertically; especially useful in combination with twist_degrees to
        avoid interpolation artifacts. Must be non-negative. Default is none.
        :param twist_degrees: Amount to twist the top cross-section relative to the
        bottom, interpolated linearly for the divisions in between. Must be finite.
        :param scale_top: Amount to scale the top (independently in X and Y). Must be
        non-negative and finite. If the scale is {0, 0}, a pure cone is formed with
        only a single vertex at the top. Note that scale is applied after twist.
        Default {1, 1}.
        """

    @staticmethod
    def revolve(cross_section: CrossSection, quality: CircularQuality | int | None = None, revolve_degrees: float = 360.0) -> Manifold:
        """
        Constructs a manifold from a set of polygons by revolving this cross-section
        around its Y-axis and then setting this as the Z-axis of the resulting
        manifold. If the polygons cross the Y-axis, only the part on the positive X
        side is used. Geometrically valid input will result in geometrically valid
        output.
        Contours with fewer than three vertices, and contours entirely on the
        negative X side, are ignored. If none remain, the result is an empty Manifold
        with no error. An invalid angle, or a non-finite vertex in a contour of at
        least three vertices, raises ManifoldError with code InvalidConstruction.
        :param cross_section: A set of non-overlapping polygons to revolve.
        :param quality: Number of segments in a full circle, see CircularQuality.
        A partial revolve uses the matching fraction of it, rounded up, ignoring an
        excess of one unit in the last place. For an exact number of divisions, use
        CircularQuality::ForDivisions().
        :param revolve_degrees: Number of degrees to revolve. Must be finite and
        nonzero. A negative value revolves the other way. Default is 360 degrees.
        """

    @staticmethod
    def level_set(sdf: Callable[[float, float, float], float], bounds: Sequence[float], edge_length: float, level: float = 0.0, tolerance: float = -1) -> Manifold:
        """
        Constructs a level-set manifold from the input Signed-Distance Function
        (SDF). This uses a form of Marching Tetrahedra (akin to Marching
        Cubes, but better for manifoldness). Instead of using a cubic grid, it uses a
        body-centered cubic grid (two shifted cubic grids). These grid points are
        snapped to the surface where possible to keep short edges from forming.
        Invalid bounds or edge_length raise ManifoldError with code
        InvalidConstruction.
        :param sdf: The signed-distance function sdf(x, y, z), which returns the
        signed distance of a given point in R^3. Positive values are inside,
        negative outside. There is no requirement that the function be a true
        distance, or even continuous.
        :param bounds: The extent of the grid as (xmin, ymin, zmin, xmax, ymax,
        zmax), the same format as bounding_box(). It must be finite with each min
        at most its max, or be the bounding_box() of an empty Manifold, which gives
        an empty result with no error.
        :param edge_length: Approximate maximum edge length of the triangles in the
        final result. Must be positive and finite. This affects grid spacing, and
        hence has a strong effect on performance. Every positive-length axis has at
        least one grid interval, including when its extent is smaller than
        edge_length.
        :param level: Extract the surface at this value of your sdf; defaults to
        zero. You can inset your mesh by using a positive value, or outset it with a
        negative value.
        :param tolerance: Ensure each vertex is within this distance of the true
        surface. Defaults to -1, which will return the interpolated
        crossing-point based on the two nearest grid points. Small positive values
        will require more sdf evaluations per output vertex.
        """

    @staticmethod
    def cylinder(height: float, radius_low: float, radius_high: float = -1.0, quality: CircularQuality | int | None = None, center: bool = False) -> Manifold:
        """
        A convenience constructor for the common case of extruding a circle. Can also
        form cones if both radii are specified.
        Non-finite dimensions raise ManifoldError with code InvalidConstruction.
        :param height: Z-extent. Must be positive and finite.
        :param radius_low: Radius of bottom circle. Must be non-negative and finite. If
        zero, radius_high must be positive and a cone with apex at the bottom is
        created.
        :param radius_high: Radius of top circle. Must be finite and can equal zero.
        Negative values, including the default, use radius_low.
        :param quality: How many line segments to use around the circle, see
        CircularQuality.
        :param center: Set to true to shift the center to the origin. Default is
        origin at the bottom.
        """

    @staticmethod
    def sphere(radius: float, quality: CircularQuality | int | None = None) -> Manifold:
        """
        Constructs a geodesic sphere of a given radius.
        :param radius: Radius of the sphere. Must be positive and finite; otherwise
        raises ManifoldError with code InvalidConstruction.
        :param quality: Number of segments in a full circle, see CircularQuality.
        This number will always be rounded up to the nearest factor of four, as this
        sphere is constructed by refining an octahedron. This means there are a
        circle of vertices on all three of the axis planes.
        """

    @staticmethod
    def reserve_ids(n: int) -> int:
        """
        Returns the first of n sequential new unique mesh IDs for marking sets of
        triangles that can be looked up after further operations. Assign to
        Mesh.runOriginalID vector.
        """

class Mesh:
    def __init__(self, vert_properties: Annotated[NDArray[numpy.float32], dict(shape=(None, None), order='C', writable=False)], tri_verts: Annotated[NDArray[numpy.uint32], dict(shape=(None, 3), order='C', writable=False)], merge_from_vert: Annotated[NDArray[numpy.uint32], dict(shape=(None,), order='C', writable=False)] | None = None, merge_to_vert: Annotated[NDArray[numpy.uint32], dict(shape=(None,), order='C', writable=False)] | None = None, run_index: Annotated[NDArray[numpy.uint32], dict(shape=(None,), order='C', writable=False)] | None = None, run_original_id: Annotated[NDArray[numpy.uint32], dict(shape=(None,), order='C', writable=False)] | None = None, run_transform: Annotated[NDArray[numpy.float32], dict(shape=(None, 3, 4), order='C', writable=False)] | None = None, run_flags: Annotated[NDArray[numpy.uint8], dict(shape=(None,), order='C', writable=False)] | None = None, face_id: Annotated[NDArray[numpy.uint32], dict(shape=(None,), order='C', writable=False)] | None = None, halfedge_tangent: Annotated[NDArray[numpy.float32], dict(shape=(None, 3, 4), order='C', writable=False)] | None = None) -> None: ...

    @property
    def vert_properties(self) -> Annotated[NDArray[numpy.float32], dict(order='C', writable=False)]: ...

    @property
    def tri_verts(self) -> Annotated[NDArray[numpy.uint32], dict(order='C', writable=False)]: ...

    @property
    def run_transform(self) -> Annotated[NDArray[numpy.float32], dict(writable=False)]:
        """
        Per-run transforms as an (n, 3, 4) array, in the layout Manifold.transform takes. Empty when the Manifold is itself an original, so use get_run_transform to read any run.
        """

    @property
    def halfedge_tangent(self) -> Annotated[NDArray[numpy.float32], dict(order='C', writable=False)]: ...

    @property
    def merge_from_vert(self) -> Annotated[NDArray[numpy.uint32], dict(order='C', writable=False)]: ...

    @property
    def merge_to_vert(self) -> Annotated[NDArray[numpy.uint32], dict(order='C', writable=False)]: ...

    @property
    def run_index(self) -> Annotated[NDArray[numpy.uint32], dict(order='C', writable=False)]: ...

    @property
    def run_original_id(self) -> Annotated[NDArray[numpy.uint32], dict(order='C', writable=False)]: ...

    @property
    def run_flags(self) -> Annotated[NDArray[numpy.uint8], dict(order='C', writable=False)]: ...

    @property
    def face_id(self) -> Annotated[NDArray[numpy.uint32], dict(order='C', writable=False)]: ...

    def backside(self, run: int) -> bool: ...

    def has_normals(self, run: int) -> bool: ...

    def get_run_transform(self, run: int) -> Double3x4:
        """
        Returns the 3x4 transform of the given run, or the identity if run_transform has no entry for it.
        """

    def merge(self, tolerance: float = 0.0) -> Mesh:
        """
        Returns a copy with mergeFromVert and mergeToVert vectors updated in order
        to create a manifold solid. If the Mesh is already manifold, or is invalid
        (fewer than 3 properties, merge vectors of different lengths, or out-of-range
        indices), the copy is unchanged. Otherwise, verts along open edges are merged
        within tolerance (the maximum of the specified tolerance and the baseline
        bounding-box tolerance), keeping any from the existing merge vectors. The
        baseline is the bounding box scale times the relative precision a Manifold
        made from this mesh gets: float epsilon for Mesh and
        MIN_RELATIVE_PRECISION for Mesh64.
        There is no guarantee the result will be manifold - this is a best-effort
        helper function designed primarily to aid in the case where a manifold
        multi-material Mesh was produced, but its merge vectors were lost due to
        a round-trip through a file format. Constructing a Manifold from the result
        will raise ManifoldError if it is not manifold.
        """

class Mesh64:
    def __init__(self, vert_properties: Annotated[NDArray[numpy.float64], dict(shape=(None, None), order='C', writable=False)], tri_verts: Annotated[NDArray[numpy.uint64], dict(shape=(None, 3), order='C', writable=False)], merge_from_vert: Annotated[NDArray[numpy.uint64], dict(shape=(None,), order='C', writable=False)] | None = None, merge_to_vert: Annotated[NDArray[numpy.uint64], dict(shape=(None,), order='C', writable=False)] | None = None, run_index: Annotated[NDArray[numpy.uint64], dict(shape=(None,), order='C', writable=False)] | None = None, run_original_id: Annotated[NDArray[numpy.uint32], dict(shape=(None,), order='C', writable=False)] | None = None, run_transform: Annotated[NDArray[numpy.float64], dict(shape=(None, 3, 4), order='C', writable=False)] | None = None, run_flags: Annotated[NDArray[numpy.uint8], dict(shape=(None,), order='C', writable=False)] | None = None, face_id: Annotated[NDArray[numpy.uint64], dict(shape=(None,), order='C', writable=False)] | None = None, halfedge_tangent: Annotated[NDArray[numpy.float64], dict(shape=(None, 3, 4), order='C', writable=False)] | None = None) -> None: ...

    @property
    def vert_properties(self) -> Annotated[NDArray[numpy.float64], dict(order='C', writable=False)]: ...

    @property
    def tri_verts(self) -> Annotated[NDArray[numpy.uint64], dict(order='C', writable=False)]: ...

    @property
    def run_transform(self) -> Annotated[NDArray[numpy.float64], dict(writable=False)]:
        """
        Per-run transforms as an (n, 3, 4) array, in the layout Manifold.transform takes. Empty when the Manifold is itself an original, so use get_run_transform to read any run.
        """

    @property
    def halfedge_tangent(self) -> Annotated[NDArray[numpy.float64], dict(order='C', writable=False)]: ...

    @property
    def merge_from_vert(self) -> Annotated[NDArray[numpy.uint64], dict(order='C', writable=False)]: ...

    @property
    def merge_to_vert(self) -> Annotated[NDArray[numpy.uint64], dict(order='C', writable=False)]: ...

    @property
    def run_index(self) -> Annotated[NDArray[numpy.uint64], dict(order='C', writable=False)]: ...

    @property
    def run_original_id(self) -> Annotated[NDArray[numpy.uint32], dict(order='C', writable=False)]: ...

    @property
    def run_flags(self) -> Annotated[NDArray[numpy.uint8], dict(order='C', writable=False)]: ...

    @property
    def face_id(self) -> Annotated[NDArray[numpy.uint64], dict(order='C', writable=False)]: ...

    def backside(self, run: int) -> bool: ...

    def has_normals(self, run: int) -> bool: ...

    def get_run_transform(self, run: int) -> Double3x4:
        """
        Returns the 3x4 transform of the given run, or the identity if run_transform has no entry for it.
        """

    def merge(self, tolerance: float = 0.0) -> Mesh64:
        """
        Returns a copy with mergeFromVert and mergeToVert vectors updated in order
        to create a manifold solid. If the Mesh is already manifold, or is invalid
        (fewer than 3 properties, merge vectors of different lengths, or out-of-range
        indices), the copy is unchanged. Otherwise, verts along open edges are merged
        within tolerance (the maximum of the specified tolerance and the baseline
        bounding-box tolerance), keeping any from the existing merge vectors. The
        baseline is the bounding box scale times the relative precision a Manifold
        made from this mesh gets: float epsilon for Mesh and
        MIN_RELATIVE_PRECISION for Mesh64.
        There is no guarantee the result will be manifold - this is a best-effort
        helper function designed primarily to aid in the case where a manifold
        multi-material Mesh was produced, but its merge vectors were lost due to
        a round-trip through a file format. Constructing a Manifold from the result
        will raise ManifoldError if it is not manifold.
        """

class RayHit:
    @property
    def original_id(self) -> int: ...

    @property
    def face_id(self) -> int: ...

    @property
    def distance(self) -> float: ...

    @property
    def position(self) -> Doublex3: ...

    @property
    def normal(self) -> Doublex3: ...

    @property
    def crossing(self) -> int: ...

class ExecutionContext:
    """
    Reports progress and allows cancellation. Another thread can call cancel() while Manifold.status(), with_precision(), get_precision(), refine*(), minkowski_*() or hull(), or this class's from_mesh() or level_set(), runs. Those calls raise ManifoldCancelled when they observe the cancel, except status(), which returns Error.Cancelled. On Python before 3.13.8, join any thread running these calls before the interpreter exits.
    """

    def __init__(self) -> None: ...

    def cancel(self) -> None: ...

    def cancelled(self) -> bool: ...

    def progress(self) -> float: ...

    @overload
    def from_mesh(self, mesh: Mesh) -> Manifold:
        """
        Ingest a Mesh into a Manifold under this context, so the ingest reports progress and observes cancellation. The result has float relative precision.
        """

    @overload
    def from_mesh(self, mesh: Mesh64) -> Manifold:
        """
        Ingest a Mesh64 into a Manifold under this context, so the ingest reports progress and observes cancellation. The result has relative precision 1e-12.
        """

    def level_set(self, sdf: Callable[[float, float, float], float], bounds: Sequence[float], edge_length: float, level: float = 0.0, tolerance: float = -1) -> Manifold:
        """
        Like Manifold.level_set, run under this context so the level-set evaluation reports progress and observes cancellation.
        """

class Error(enum.Enum):
    def __str__(self) -> str:
        """
        A short English description of the error, the same text every binding uses.
        """

    NoError = 0

    NonFiniteVertex = 1

    NotManifold = 2

    VertexOutOfBounds = 3

    PropertiesWrongLength = 4

    MissingPositionProperties = 5

    MergeVectorsDifferentLengths = 6

    MergeIndexOutOfBounds = 7

    TransformWrongLength = 8

    RunIndexWrongLength = 9

    FaceIDWrongLength = 10

    InvalidConstruction = 11

    ResultTooLarge = 12

    InvalidTangents = 13

    Cancelled = 14

class JoinType(enum.Enum):
    Square = 0
    """
    Squaring is applied uniformly at all joins where the internal join angle is less that 90 degrees. The squared edge will be at exactly the offset distance from the join vertex.
    """

    Round = 1
    """
    Rounding is applied to all joins that have convex external angles, and it maintains the exact offset distance from the join vertex.
    """

    Miter = 2
    """
    There's a necessary limit to mitered joins (to avoid narrow angled joins producing excessively long and narrow [spikes](http://www.angusj.com/clipper2/Docs/Units/Clipper.Offset/Classes/ClipperOffset/Properties/MiterLimit.htm)). So where mitered joins would exceed a given maximum miter distance (relative to the offset distance), these are 'squared' instead.
    """

    Bevel = 3
    """
    Bevelled joins are similar to 'squared' joins except that squaring won't occur at a fixed distance. While bevelled joins may not be as pretty as squared joins, bevelling is much easier (ie faster) than squaring. And perhaps this is why bevelling rather than squaring is preferred in numerous graphics display formats (including [SVG](https://developer.mozilla.org/en-US/docs/Web/SVG/Attribute/stroke-linejoin) and [PDF](https://helpx.adobe.com/indesign/using/applying-line-stroke-settings.html) document formats).
    """

class OpType(enum.Enum):
    """Operation types for batch_boolean"""

    Add = 0

    Subtract = 1

    Intersect = 2

class CrossSection:
    """
    Two-dimensional cross sections guaranteed to be without self-intersections, or overlaps between polygons (from construction onwards). Polygon clipping (boolean) and offsetting use Manifold's own robust floating-point predicates.
    """

    @overload
    def __init__(self) -> None:
        """
        The default constructor is an empty cross-section (containing no contours).
        """

    @overload
    def __init__(self, contours: Sequence[DoubleNx2Input]) -> None:
        """
        Create a 2d cross-section from a set of contours (complex polygons). A
        boolean union operation (with the Positive filling rule) is performed to
        combine overlapping polygons and ensure the resulting CrossSection is free
        of intersections.
        :param contours: A set of closed paths describing zero or more complex
        polygons.
        """

    @overload
    def __init__(self, contour: DoubleNx2Input) -> None:
        """
        Create a 2d cross-section from a single contour. A boolean union operation
        is performed to ensure the resulting CrossSection is free of
        self-intersections.
        :param contour: A closed path outlining the desired cross-section.
        """

    @overload
    @staticmethod
    def even_odd(contours: Sequence[DoubleNx2Input]) -> CrossSection:
        """
        Create a 2d cross-section from a set of contours, reading them by the
        even-odd rule: a sub-region is filled when its winding number is odd, so
        overlapping an odd number of contours fills and overlapping an even number
        leaves a hole. The constructors instead use the positive rule (filled where
        the winding number is greater than zero), which ignores contour count and
        only cares about direction. Use this to take input authored for an even-odd
        tool such as OpenSCAD.
        The rule only decides how these contours are read. The result is regularized
        and normal-oriented like any other CrossSection, so every later operation
        behaves the same. Note that Manifold::Extrude and Manifold::Revolve take raw
        contours straight to the triangulator without applying any fill rule, so
        even-odd input has to be regularized here first, by passing
        EvenOdd(contours).ToPolygons() to them.
        :param contours: A set of closed paths describing zero or more complex
        polygons.
        """

    @overload
    @staticmethod
    def even_odd(contour: DoubleNx2Input) -> CrossSection:
        """
        Create a 2d cross-section from a single contour, reading it by the even-odd
        rule rather than the positive rule the constructors use. See
        CrossSection::EvenOdd(const Polygons&).
        :param contour: A closed path outlining the desired cross-section.
        """

    @overload
    @staticmethod
    def non_zero(contours: Sequence[DoubleNx2Input]) -> CrossSection:
        """
        Create a 2d cross-section from a set of contours using the nonzero winding
        rule: a sub-region is filled whenever its signed winding number is not zero.
        Both clockwise and counter-clockwise contours can enclose solid regions;
        oppositely wound overlapping contours cancel where their windings sum to
        zero. Unlike even-odd fill, a winding of two is still filled.
        The rule only controls how the input contours are read. The result has
        normal-oriented boundaries like any other CrossSection, so later operations
        retain their usual behavior. Manifold::Extrude and Manifold::Revolve take raw
        contours without applying a fill rule; regularize nonzero input here first
        and pass NonZero(contours).ToPolygons() to them.
        :param contours: A set of closed paths describing zero or more complex
        polygons.
        """

    @overload
    @staticmethod
    def non_zero(contour: DoubleNx2Input) -> CrossSection:
        """
        Create a 2d cross-section from a single contour using the nonzero winding
        rule. See CrossSection::NonZero(const Polygons&).
        :param contour: A closed path outlining the desired cross-section.
        """

    def area(self) -> float:
        """
        Return the total area covered by complex polygons making up the
        CrossSection.
        """

    def winding_number(self, points: DoubleNx2Input) -> list[int]:
        """
        Returns the winding number of this CrossSection around each of the given
        points: 1 for points inside and 0 for points outside, including in holes. A
        point on or within rounding of the boundary may give either value. A
        non-finite point gives 0.
        :param points: The 2D query points.
        """

    def num_vert(self) -> int:
        """Return the number of vertices in the CrossSection."""

    def num_contour(self) -> int:
        """
        Return the number of contours (both outer and inner paths) in the
        CrossSection.
        """

    def is_empty(self) -> bool:
        """Does the CrossSection contain any contours?"""

    def bounds(self) -> tuple:
        """
        Return bounding box of CrossSection as tuple(min_x, min_y, max_x, max_y)
        """

    def translate(self, v: Doublex2) -> CrossSection:
        """
        Move this CrossSection in space. This operation can be chained. Transforms
        are combined and applied lazily.
        :param v: The vector to add to every vertex.
        """

    def rotate(self, degrees: float) -> CrossSection:
        """
        Applies a (Z-axis) rotation to the CrossSection, in degrees. This operation
        can be chained. Transforms are combined and applied lazily.
        :param degrees: degrees about the Z-axis to rotate.
        """

    @overload
    def scale(self, v: Doublex2) -> CrossSection:
        """
        Scale this CrossSection in space. This operation can be chained. Transforms
        are combined and applied lazily.
        :param v: The vector to multiply every vertex by per component.
        """

    @overload
    def scale(self, s: float) -> CrossSection:
        """
        Scale this CrossSection in space. This operation can be chained. Transforms are combined and applied lazily.

        :param s: The scalar to multiply every vertex by per component.
        """

    def mirror(self, normal: Doublex2) -> CrossSection:
        """
        Mirror this CrossSection over the arbitrary axis whose normal is described by
        the unit form of the given vector. A zero vector, or one with a non-finite
        component, gives an empty CrossSection. This operation can be chained.
        Transforms are combined and applied lazily.
        :param normal: The normal vector of the axis to be mirrored over
        """

    def transform(self, m: Double2x3) -> CrossSection:
        """
        Transform this CrossSection in space. The first two columns form a 2x2
        matrix transform and the last is a translation vector. This operation can
        be chained. Transforms are combined and applied lazily.
        :param m: The affine transform matrix to apply to all the vertices.
        """

    def warp(self, warp_func: Callable[[Doublex2], Doublex2]) -> CrossSection:
        """
        Move the vertices of this CrossSection (creating a new one) according to
        any arbitrary input function, followed by a union operation (with a
        Positive fill rule) that ensures any introduced intersections are not
        included in the result.
        :param warp_func: A function that takes the original vertex position and
        return the new position.
        """

    def warp_batch(self, warp_func: Callable[[DoubleNx2], object]) -> CrossSection:
        """
        Same as CrossSection::warp but calls warpFunc with
        an ndarray[n, 2] instead of processing only one vertex at a time.
        :param warp_func: A function that takes multiple vertex positions as an
        ndarray[n, 2] and returns the new vertex positions. The result should have the
        same shape as the input.
        """

    def simplify(self, tolerance: float = 0) -> CrossSection:
        """
        Remove vertices from the contours in this CrossSection that are less than
        the specified distance tolerance from an imaginary line that passes through
        its two adjacent vertices. Near duplicate vertices and collinear points
        will be removed at lower tolerances, with elimination of line segments
        becoming increasingly aggressive with larger tolerances.
        It is recommended to apply this function following Offset, in order to
        clean up any spurious tiny line segments introduced that do not improve
        quality in any meaningful way. This is particularly important if further
        offseting operations are to be performed, which would compound the issue.
        :param tolerance: Default 0 uses the cross-section's own tolerance, which is
        geometry-scale-derived and may be larger than a fixed epsilon for
        large-coordinate geometry. Pass an explicit value to override.
        """

    def offset(self, delta: float, join_type: JoinType = JoinType.Round, miter_limit: float = 2.0, quality: CircularQuality | int | None = None) -> CrossSection:
        """
        Inflate the contours in CrossSection by the specified delta, handling
        corners according to the given JoinType.
        :param delta: Positive deltas will cause the expansion of outlining contours
        to expand, and retraction of inner (hole) contours. Negative deltas will
        have the opposite effect.
        :param join_type: The join type specifying the treatment of contour joins
        (corners). Defaults to Round.
        :param miter_limit: The maximum distance in multiples of delta that vertices
        can be offset from their original positions with before squaring is
        applied, <B>when the join type is Miter</B> (default is 2, which is the
        minimum allowed). See the [Clipper2
        MiterLimit](http://www.angusj.com/clipper2/Docs/Units/Clipper.Offset/Classes/ClipperOffset/Properties/MiterLimit.htm)
        page for a visual example.
        :param quality: Number of segments per 360 degrees of
        <B>JoinType::Round</B> corners (roughly, the number of vertices that
        will be added to each contour), see CircularQuality.
        """

    def __add__(self, arg: CrossSection, /) -> CrossSection:
        """Compute the boolean union between two cross-sections."""

    def __sub__(self, arg: CrossSection, /) -> CrossSection:
        """
        Compute the boolean difference of a (clip) cross-section from another
        (subject).
        """

    def __xor__(self, arg: CrossSection, /) -> CrossSection:
        """Compute the boolean intersection between two cross-sections."""

    def hull(self) -> CrossSection:
        """Compute the convex hull of this cross-section."""

    @staticmethod
    def batch_hull(cross_sections: Sequence[CrossSection]) -> CrossSection:
        """
        Compute the convex hull enveloping a set of cross-sections.
        :param cross_sections: A vector of cross-sections over which to compute a
        convex hull.
        """

    @staticmethod
    def hull_points(points: DoubleNx2Input) -> CrossSection:
        """
        Compute the convex hull of a set of points. If the given points are fewer
        than 3, an empty CrossSection will be returned.
        :param points: A vector of 2-dimensional points over which to compute a
        convex hull.
        """

    def decompose(self) -> list[CrossSection]:
        """
        This operation returns a vector of CrossSections that are topologically
        disconnected, each containing one outline contour with zero or more
        holes.
        """

    @staticmethod
    def batch_boolean(cross_sections: Sequence[CrossSection], op: OpType) -> CrossSection:
        """
        Perform the given boolean operation on a list of CrossSections. In case of
        Subtract, all CrossSections in the tail are differenced from the head.
        """

    def to_polygons(self) -> list[DoubleNx2]:
        """Return the contours of this CrossSection as a Polygons."""

    def extrude(self, height: float, n_divisions: int = 0, twist_degrees: float = 0.0, scale_top: Doublex2 = (1.0, 1.0)) -> Manifold:
        """
        Constructs a manifold from a set of polygons by extruding them along the
        Z-axis.
        Note that high twist_degrees with small n_divisions may cause
        self-intersection. This is not checked here and it is up to the user to
        choose the correct parameters.
        Contours with fewer than three vertices are ignored. If none remain, the
        result is an empty Manifold with no error. An invalid parameter or a
        non-finite vertex in a remaining contour raises ManifoldError with code InvalidConstruction.
        :param cross_section: A set of non-overlapping polygons to extrude.
        :param height: Z-extent of extrusion. Must be positive and finite.
        :param n_divisions: Number of extra copies of the cross-section to insert into
        the shape vertically; especially useful in combination with twist_degrees to
        avoid interpolation artifacts. Must be non-negative. Default is none.
        :param twist_degrees: Amount to twist the top cross-section relative to the
        bottom, interpolated linearly for the divisions in between. Must be finite.
        :param scale_top: Amount to scale the top (independently in X and Y). Must be
        non-negative and finite. If the scale is {0, 0}, a pure cone is formed with
        only a single vertex at the top. Note that scale is applied after twist.
        Default {1, 1}.
        """

    def revolve(self, quality: CircularQuality | int | None = None, revolve_degrees: float = 360.0) -> Manifold:
        """
        Constructs a manifold from a set of polygons by revolving this cross-section
        around its Y-axis and then setting this as the Z-axis of the resulting
        manifold. If the polygons cross the Y-axis, only the part on the positive X
        side is used. Geometrically valid input will result in geometrically valid
        output.
        Contours with fewer than three vertices, and contours entirely on the
        negative X side, are ignored. If none remain, the result is an empty Manifold
        with no error. An invalid angle, or a non-finite vertex in a contour of at
        least three vertices, raises ManifoldError with code InvalidConstruction.
        :param cross_section: A set of non-overlapping polygons to revolve.
        :param quality: Number of segments in a full circle, see CircularQuality.
        A partial revolve uses the matching fraction of it, rounded up, ignoring an
        excess of one unit in the last place. For an exact number of divisions, use
        CircularQuality::ForDivisions().
        :param revolve_degrees: Number of degrees to revolve. Must be finite and
        nonzero. A negative value revolves the other way. Default is 360 degrees.
        """

    @staticmethod
    def square(size: Doublex2, center: bool = False) -> CrossSection:
        """
        Constructs a square with the given XY dimensions. By default it is
        positioned in the first quadrant, touching the origin. If any dimensions in
        size are negative or non-finite, or if all are zero, an empty CrossSection
        will be returned.
        :param size: The X, and Y dimensions of the square.
        :param center: Set to true to shift the center to the origin.
        """

    @staticmethod
    def circle(radius: float, quality: CircularQuality | int | None = None) -> CrossSection:
        """
        Constructs a circle of a given radius.
        :param radius: Radius of the circle. Must be positive and finite; otherwise
        returns an empty CrossSection.
        :param quality: Number of segments in a full circle, see CircularQuality.
        """
