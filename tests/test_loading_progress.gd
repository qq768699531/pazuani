extends SceneTree

var failures: int = 0

func _initialize() -> void:
	call_deferred("_run")

func _check(condition: bool, message: String) -> void:
	if not condition:
		failures += 1
		push_error("FAIL: " + message)

func _run() -> void:
	var scene: PackedScene = load("res://content/screens/pre_login.tscn")
	var screen: ReferenceInterface = scene.instantiate() as ReferenceInterface
	root.add_child(screen)
	await process_frame
	var progress: LoadingProgress = screen.loading_progress
	var changes: Array[Vector2i] = []
	progress.changed.connect(func(completed: int, total: int) -> void:
		changes.append(Vector2i(completed, total))
	)
	_check(progress.completed == 0 and progress.total == 0, "no pending work is fabricated")
	_check(progress.observe_pending(2, 1), "initial counts accepted")
	_check(Vector2i(progress.completed, progress.total) == Vector2i(0, 3), "sources are combined")
	_check(progress.observe_pending(1, 1), "reduced pending counts accepted")
	_check(Vector2i(progress.completed, progress.total) == Vector2i(1, 3), "completion increases as pending falls")
	_check(progress.observe_pending(5, 1), "additional requests accepted")
	_check(Vector2i(progress.completed, progress.total) == Vector2i(1, 6), "larger peak preserves completed count")
	_check(progress.observe_pending(0, 0), "zero pending accepted")
	_check(Vector2i(progress.completed, progress.total) == Vector2i(6, 6), "all observed requests complete")
	_check(progress.observe_pending(0, 0), "repeated counts accepted")
	progress.reset()
	_check(Vector2i(progress.completed, progress.total) == Vector2i.ZERO, "new loading cycle resets counts")
	_check(changes == [Vector2i(0, 3), Vector2i(1, 3), Vector2i(1, 6), Vector2i(6, 6), Vector2i.ZERO],
		"change signals report only changes, including reset")
	screen.free()
	print("loading progress checks: %d failures" % failures)
	quit(1 if failures else 0)
