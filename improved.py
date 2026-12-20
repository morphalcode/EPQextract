import math
import random
from dataclasses import dataclass
from enum import Enum, auto

import pygame


# ============================================================
# Configuration
# ============================================================

WINDOW_WIDTH = 1280
WINDOW_HEIGHT = 720

TABLE_WIDTH = 1152
TABLE_HEIGHT = 648

BALL_RADIUS = 10

FPS = 60

BACKGROUND_COLOR = (255, 255, 255)
BALL_COLOR = (0, 0, 255)
HOLE_COLOR = (0, 0, 0)
CUE_COLOR = (0, 0, 0)

PATH_COLOR = (210, 210, 210)
BEST_PATH_COLOR = (0, 200, 0)
SECOND_PATH_COLOR = (255, 165, 0)

TEXT_COLOR = (0, 0, 0)
TABLE_OUTLINE_COLOR = (100, 100, 100)


# ============================================================
# Basic geometry
# ============================================================

@dataclass(frozen=True)
class Vec2:
    x: float
    y: float

    def __add__(self, other):
        return Vec2(
            self.x + other.x,
            self.y + other.y
        )

    def __sub__(self, other):
        return Vec2(
            self.x - other.x,
            self.y - other.y
        )

    def __mul__(self, scalar):
        return Vec2(
            self.x * scalar,
            self.y * scalar
        )

    def length(self):
        return math.hypot(
            self.x,
            self.y
        )

    def distance_to(self, other):
        return (self - other).length()

    def normalised(self):
        length = self.length()

        if length == 0:
            return Vec2(0, 0)

        return Vec2(
            self.x / length,
            self.y / length
        )

    def as_tuple(self):
        return (
            self.x,
            self.y
        )


def midpoint(a: Vec2, b: Vec2) -> Vec2:
    return Vec2(
        (a.x + b.x) / 2,
        (a.y + b.y) / 2
    )


# ============================================================
# Game models
# ============================================================

class NodeType(Enum):
    CUE = auto()
    BALL = auto()
    POCKET = auto()
    BOUNCE = auto()


@dataclass
class Node:
    name: str
    position: Vec2
    node_type: NodeType


@dataclass
class Table:
    left: float
    top: float
    right: float
    bottom: float

    @property
    def width(self):
        return self.right - self.left

    @property
    def height(self):
        return self.bottom - self.top


@dataclass
class ShotPath:
    nodes: list[Node]

    distance: float = 0
    collisions: int = 0
    bounces: int = 0
    score: float = 0


# ============================================================
# Geometry calculations
# ============================================================

def compute_contact_position(
    previous_position: Vec2,
    ball_position: Vec2,
    radius: float
) -> Vec2:
    """
    Calculates the point where the centre of the incoming ball
    needs to be when it contacts another ball.
    """

    direction = previous_position - ball_position

    if direction.length() == 0:
        return ball_position

    offset = direction.normalised() * (radius * 2)

    return ball_position - offset


def is_forward_direction(
    previous_position: Vec2,
    current_position: Vec2,
    candidate_position: Vec2
) -> bool:
    """
    Returns True when candidate_position lies broadly in the
    forward direction of travel.
    """

    incoming = current_position - previous_position
    outgoing = candidate_position - current_position

    dot_product = (
        incoming.x * outgoing.x
        + incoming.y * outgoing.y
    )

    return dot_product > 0


def reflect_point_horizontal(
    point: Vec2,
    wall_y: float
) -> Vec2:
    """
    Reflect a point over a horizontal cushion.
    """

    return Vec2(
        point.x,
        2 * wall_y - point.y
    )


def reflect_point_vertical(
    point: Vec2,
    wall_x: float
) -> Vec2:
    """
    Reflect a point over a vertical cushion.
    """

    return Vec2(
        2 * wall_x - point.x,
        point.y
    )


def line_horizontal_intersection(
    start: Vec2,
    target: Vec2,
    wall_y: float
) -> Vec2 | None:
    """
    Finds where the line between start and target intersects
    a horizontal line y = wall_y.
    """

    dy = target.y - start.y

    if dy == 0:
        return None

    t = (
        wall_y - start.y
    ) / dy

    x = (
        start.x
        + t * (target.x - start.x)
    )

    return Vec2(
        x,
        wall_y
    )


def line_vertical_intersection(
    start: Vec2,
    target: Vec2,
    wall_x: float
) -> Vec2 | None:
    """
    Finds where the line between start and target intersects
    a vertical line x = wall_x.
    """

    dx = target.x - start.x

    if dx == 0:
        return None

    t = (
        wall_x - start.x
    ) / dx

    y = (
        start.y
        + t * (target.y - start.y)
    )

    return Vec2(
        wall_x,
        y
    )


def calculate_bounce_points(
    start: Vec2,
    target: Vec2,
    table: Table
) -> list[Vec2]:
    """
    Calculates possible single-cushion bounce points using
    reflected geometry.
    """

    points = []

    # --------------------------------------------------------
    # Top cushion
    # --------------------------------------------------------

    reflected_target = reflect_point_horizontal(
        target,
        table.top
    )

    point = line_horizontal_intersection(
        start,
        reflected_target,
        table.top
    )

    if (
        point is not None
        and table.left <= point.x <= table.right
    ):
        points.append(point)

    # --------------------------------------------------------
    # Bottom cushion
    # --------------------------------------------------------

    reflected_target = reflect_point_horizontal(
        target,
        table.bottom
    )

    point = line_horizontal_intersection(
        start,
        reflected_target,
        table.bottom
    )

    if (
        point is not None
        and table.left <= point.x <= table.right
    ):
        points.append(point)

    # --------------------------------------------------------
    # Left cushion
    # --------------------------------------------------------

    reflected_target = reflect_point_vertical(
        target,
        table.left
    )

    point = line_vertical_intersection(
        start,
        reflected_target,
        table.left
    )

    if (
        point is not None
        and table.top <= point.y <= table.bottom
    ):
        points.append(point)

    # --------------------------------------------------------
    # Right cushion
    # --------------------------------------------------------

    reflected_target = reflect_point_vertical(
        target,
        table.right
    )

    point = line_vertical_intersection(
        start,
        reflected_target,
        table.right
    )

    if (
        point is not None
        and table.top <= point.y <= table.bottom
    ):
        points.append(point)

    return points


# ============================================================
# Path search
# ============================================================

class PathFinder:
    def __init__(
        self,
        balls: list[Node],
        cue: Node,
        table: Table,
        radius: float,
        max_depth: int = 6,
        max_bounces: int = 1
    ):
        self.balls = balls
        self.cue = cue
        self.table = table
        self.radius = radius

        self.max_depth = max_depth
        self.max_bounces = max_bounces

    def find_paths(
        self,
        start: Node,
        end: Node
    ) -> list[ShotPath]:

        results = []

        self._search(
            current=start,
            target=end,
            path=[start],
            results=results
        )

        return results

    def _search(
        self,
        current: Node,
        target: Node,
        path: list[Node],
        results: list[ShotPath]
    ):

        if len(path) > self.max_depth:
            return

        if current is target:

            contains_object_ball = any(
                node.node_type == NodeType.BALL
                for node in path
            )

            if contains_object_ball:
                results.append(
                    ShotPath(
                        nodes=path.copy()
                    )
                )

            return

        existing_bounces = sum(
            node.node_type == NodeType.BOUNCE
            for node in path
        )

        contains_object_ball = any(
            node.node_type == NodeType.BALL
            for node in path
        )

        candidates = list(self.balls)

        if contains_object_ball:
            candidates.append(self.cue)

        for candidate in candidates:

            if candidate in path:
                continue

            if not self._candidate_is_forward(
                path,
                current,
                candidate
            ):
                continue

            # ------------------------------------------------
            # Direct connection
            # ------------------------------------------------

            self._search(
                current=candidate,
                target=target,
                path=path + [candidate],
                results=results
            )

            # ------------------------------------------------
            # Single cushion bounce
            # ------------------------------------------------

            if existing_bounces >= self.max_bounces:
                continue

            start_position = (
                self._effective_start_position(
                    path,
                    current
                )
            )

            bounce_points = (
                calculate_bounce_points(
                    start_position,
                    candidate.position,
                    self.table
                )
            )

            for bounce_position in bounce_points:

                bounce = Node(
                    name="BOUNCE",
                    position=bounce_position,
                    node_type=NodeType.BOUNCE
                )

                if not self._candidate_is_forward(
                    path,
                    current,
                    bounce
                ):
                    continue

                self._search(
                    current=candidate,
                    target=target,
                    path=path + [
                        bounce,
                        candidate
                    ],
                    results=results
                )

    def _effective_start_position(
        self,
        path: list[Node],
        current: Node
    ) -> Vec2:

        if len(path) == 1:
            return current.position

        previous = path[-2]

        if current.node_type == NodeType.BOUNCE:
            return current.position

        return compute_contact_position(
            previous.position,
            current.position,
            self.radius
        )

    def _candidate_is_forward(
        self,
        path: list[Node],
        current: Node,
        candidate: Node
    ) -> bool:

        if len(path) == 1:
            return True

        previous = path[-2]

        return is_forward_direction(
            previous.position,
            current.position,
            candidate.position
        )


# ============================================================
# Scoring
# ============================================================

class PathScorer:

    DISTANCE_WEIGHT = 1.0
    COLLISION_WEIGHT = 100.0
    BOUNCE_WEIGHT = 200.0

    def __init__(
        self,
        radius: float
    ):
        self.radius = radius

    def analyse(
        self,
        path: ShotPath
    ) -> ShotPath:

        distance = 0
        collisions = 0
        bounces = 0

        current_position = (
            path.nodes[0].position
        )

        for node in path.nodes[1:]:

            if node.node_type == NodeType.BOUNCE:

                next_position = node.position
                bounces += 1

            else:

                next_position = (
                    compute_contact_position(
                        current_position,
                        node.position,
                        self.radius
                    )
                )

                if node.node_type == NodeType.BALL:
                    collisions += 1

            distance += (
                current_position.distance_to(
                    next_position
                )
            )

            current_position = next_position

        path.distance = distance
        path.collisions = collisions
        path.bounces = bounces

        path.score = (
            distance * self.DISTANCE_WEIGHT
            + collisions * self.COLLISION_WEIGHT
            + bounces * self.BOUNCE_WEIGHT
        )

        return path


# ============================================================
# Rendering
# ============================================================

class Renderer:
    def __init__(
        self,
        screen,
        font,
        table: Table,
        radius: float
    ):
        self.screen = screen
        self.font = font
        self.table = table
        self.radius = radius

    def clear(self):
        self.screen.fill(
            BACKGROUND_COLOR
        )

    def draw_table(self):

        pygame.draw.rect(
            self.screen,
            TABLE_OUTLINE_COLOR,
            pygame.Rect(
                self.table.left,
                self.table.top,
                self.table.width,
                self.table.height
            ),
            width=2
        )

    def draw_node(
        self,
        node: Node
    ):

        if node.node_type == NodeType.POCKET:

            pygame.draw.circle(
                self.screen,
                HOLE_COLOR,
                node.position.as_tuple(),
                int(self.radius * 1.6)
            )

        elif node.node_type == NodeType.CUE:

            pygame.draw.circle(
                self.screen,
                CUE_COLOR,
                node.position.as_tuple(),
                self.radius,
                width=2
            )

        elif node.node_type == NodeType.BALL:

            pygame.draw.circle(
                self.screen,
                BALL_COLOR,
                node.position.as_tuple(),
                self.radius
            )

            pygame.draw.circle(
                self.screen,
                BALL_COLOR,
                node.position.as_tuple(),
                self.radius * 2,
                width=1
            )

            label = self.font.render(
                node.name,
                True,
                TEXT_COLOR
            )

            self.screen.blit(
                label,
                (
                    node.position.x
                    + self.radius,
                    node.position.y
                )
            )

    def draw_path(
        self,
        path: ShotPath,
        color,
        width=1,
        show_distances=False
    ):

        current_position = (
            path.nodes[0].position
        )

        for node in path.nodes[1:]:

            if node.node_type == NodeType.BOUNCE:

                next_position = node.position

            else:

                next_position = (
                    compute_contact_position(
                        current_position,
                        node.position,
                        self.radius
                    )
                )

            pygame.draw.line(
                self.screen,
                color,
                current_position.as_tuple(),
                next_position.as_tuple(),
                width
            )

            if show_distances:

                distance = (
                    current_position.distance_to(
                        next_position
                    )
                )

                centre = midpoint(
                    current_position,
                    next_position
                )

                label = self.font.render(
                    f"{distance:.1f}",
                    True,
                    TEXT_COLOR
                )

                self.screen.blit(
                    label,
                    centre.as_tuple()
                )

            current_position = next_position


# ============================================================
# Application
# ============================================================

class PoolPlannerApp:
    def __init__(self):

        pygame.init()
        pygame.font.init()

        self.screen = (
            pygame.display.set_mode(
                (
                    WINDOW_WIDTH,
                    WINDOW_HEIGHT
                )
            )
        )

        pygame.display.set_caption(
            "Pool Shot Planner"
        )

        self.font = (
            pygame.font.SysFont(
                "Arial",
                18
            )
        )

        self.clock = pygame.time.Clock()

        # ----------------------------------------------------
        # Table setup
        # ----------------------------------------------------

        horizontal_margin = (
            WINDOW_WIDTH
            - TABLE_WIDTH
        ) / 2

        vertical_margin = (
            WINDOW_HEIGHT
            - TABLE_HEIGHT
        ) / 2

        self.table = Table(
            left=horizontal_margin,
            top=vertical_margin,
            right=horizontal_margin + TABLE_WIDTH,
            bottom=vertical_margin + TABLE_HEIGHT
        )

        # ----------------------------------------------------
        # Cue ball
        # ----------------------------------------------------

        cue_position = Vec2(
            random.randint(
                int(
                    self.table.left
                    + BALL_RADIUS
                ),
                int(
                    self.table.right
                    - BALL_RADIUS
                )
            ),
            random.randint(
                int(
                    self.table.top
                    + BALL_RADIUS
                ),
                int(
                    self.table.bottom
                    - BALL_RADIUS
                )
            )
        )

        self.cue = Node(
            "CUE",
            cue_position,
            NodeType.CUE
        )

        # ----------------------------------------------------
        # Six standard pool pockets
        # ----------------------------------------------------

        table_middle_x = (
            self.table.left
            + self.table.right
        ) / 2

        self.pockets = [

            Node(
                "TOP_LEFT",
                Vec2(
                    self.table.left,
                    self.table.top
                ),
                NodeType.POCKET
            ),

            Node(
                "TOP_MIDDLE",
                Vec2(
                    table_middle_x,
                    self.table.top
                ),
                NodeType.POCKET
            ),

            Node(
                "TOP_RIGHT",
                Vec2(
                    self.table.right,
                    self.table.top
                ),
                NodeType.POCKET
            ),

            Node(
                "BOTTOM_LEFT",
                Vec2(
                    self.table.left,
                    self.table.bottom
                ),
                NodeType.POCKET
            ),

            Node(
                "BOTTOM_MIDDLE",
                Vec2(
                    table_middle_x,
                    self.table.bottom
                ),
                NodeType.POCKET
            ),

            Node(
                "BOTTOM_RIGHT",
                Vec2(
                    self.table.right,
                    self.table.bottom
                ),
                NodeType.POCKET
            ),
        ]

        # ----------------------------------------------------
        # Object balls
        # ----------------------------------------------------

        self.balls = [

            Node(
                "A",
                Vec2(1000, 600),
                NodeType.BALL
            ),

            Node(
                "B",
                Vec2(800, 150),
                NodeType.BALL
            ),

            Node(
                "C",
                Vec2(850, 500),
                NodeType.BALL
            ),

            Node(
                "D",
                Vec2(200, 250),
                NodeType.BALL
            ),

            Node(
                "E",
                Vec2(400, 550),
                NodeType.BALL
            ),

            Node(
                "F",
                Vec2(100, 600),
                NodeType.BALL
            ),
        ]

        # ----------------------------------------------------
        # Path finder
        # ----------------------------------------------------

        self.path_finder = PathFinder(
            balls=self.balls,
            cue=self.cue,
            table=self.table,
            radius=BALL_RADIUS,
            max_depth=6,
            max_bounces=1
        )

        # ----------------------------------------------------
        # Scorer
        # ----------------------------------------------------

        self.scorer = PathScorer(
            radius=BALL_RADIUS
        )

        # ----------------------------------------------------
        # Renderer
        # ----------------------------------------------------

        self.renderer = Renderer(
            screen=self.screen,
            font=self.font,
            table=self.table,
            radius=BALL_RADIUS
        )

        self.paths = []

        self.calculate_paths()

    # ========================================================
    # Path calculation
    # ========================================================

    def calculate_paths(self):

        paths = []

        for pocket in self.pockets:

            pocket_paths = (
                self.path_finder.find_paths(
                    pocket,
                    self.cue
                )
            )

            paths.extend(
                pocket_paths
            )

        analysed_paths = [
            self.scorer.analyse(path)
            for path in paths
        ]

        self.paths = sorted(
            analysed_paths,
            key=lambda path: path.score
        )

        print()
        print(
            f"Found {len(self.paths)} candidate paths"
        )

        if self.paths:

            best = self.paths[0]

            print()
            print("Best path")
            print("---------")

            print(
                " -> ".join(
                    node.name
                    for node in best.nodes
                )
            )

            print(
                f"Distance: "
                f"{best.distance:.2f}"
            )

            print(
                f"Collisions: "
                f"{best.collisions}"
            )

            print(
                f"Bounces: "
                f"{best.bounces}"
            )

            print(
                f"Score: "
                f"{best.score:.2f}"
            )

    # ========================================================
    # Drawing
    # ========================================================

    def draw(self):

        self.renderer.clear()
        self.renderer.draw_table()

        # Draw all possible candidate paths
        for path in self.paths:

            self.renderer.draw_path(
                path,
                PATH_COLOR,
                width=1,
                show_distances=False
            )

        # Draw second best path
        if len(self.paths) > 1:

            self.renderer.draw_path(
                self.paths[1],
                SECOND_PATH_COLOR,
                width=3
            )

        # Draw best path
        if self.paths:

            self.renderer.draw_path(
                self.paths[0],
                BEST_PATH_COLOR,
                width=4,
                show_distances=True
            )

        # Draw pockets
        for pocket in self.pockets:

            self.renderer.draw_node(
                pocket
            )

        # Draw cue ball
        self.renderer.draw_node(
            self.cue
        )

        # Draw object balls
        for ball in self.balls:

            self.renderer.draw_node(
                ball
            )

        self.draw_stats()

    # ========================================================
    # Stats overlay
    # ========================================================

    def draw_stats(self):

        if not self.paths:
            return

        best = self.paths[0]

        lines = [

            "Best path:",

            " -> ".join(
                node.name
                for node in best.nodes
            ),

            f"Distance: "
            f"{best.distance:.1f}",

            f"Collisions: "
            f"{best.collisions}",

            f"Bounces: "
            f"{best.bounces}",

            f"Score: "
            f"{best.score:.1f}",

            f"Candidates: "
            f"{len(self.paths)}",

            "",
            "Press R for new cue position"
        ]

        x = 80
        y = 50

        for line in lines:

            label = self.font.render(
                line,
                True,
                TEXT_COLOR
            )

            self.screen.blit(
                label,
                (
                    x,
                    y
                )
            )

            y += 24

    # ========================================================
    # Random cue position
    # ========================================================

    def randomise_cue(self):

        self.cue.position = Vec2(
            random.randint(
                int(
                    self.table.left
                    + BALL_RADIUS
                ),
                int(
                    self.table.right
                    - BALL_RADIUS
                )
            ),

            random.randint(
                int(
                    self.table.top
                    + BALL_RADIUS
                ),
                int(
                    self.table.bottom
                    - BALL_RADIUS
                )
            )
        )

        self.calculate_paths()

    # ========================================================
    # Main loop
    # ========================================================

    def run(self):

        running = True

        while running:

            for event in pygame.event.get():

                if event.type == pygame.QUIT:
                    running = False

                elif event.type == pygame.KEYDOWN:

                    if event.key == pygame.K_r:
                        self.randomise_cue()

            self.draw()

            pygame.display.flip()

            self.clock.tick(FPS)

        pygame.quit()


# ============================================================
# Entry point
# ============================================================

if __name__ == "__main__":

    app = PoolPlannerApp()
    app.run()