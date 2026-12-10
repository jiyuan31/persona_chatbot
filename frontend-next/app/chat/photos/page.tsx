"use client";

import { useQuery, useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { useEffect, useLayoutEffect, useRef, useState } from "react";
import { LiveAnnouncer } from "@/components/LiveAnnouncer";
import { LoadingLine } from "@/components/LoadingLine";
import { MenuIcon } from "@/components/MenuIcons";
import { ReportProblem } from "@/components/ReportProblem";
import {
  albumColumns,
  placeTiles,
  TILE_GAP,
  tileRatio,
  type TilePlace,
} from "@/lib/albumTiles";
import { api, ApiError } from "@/lib/api";
import { focusSoon } from "@/lib/focus";
import { prepareImageWithSize } from "@/lib/images";
import { pageQueries } from "@/lib/pageQueries";
import { keys } from "@/lib/queryKeys";
import type { PhotoWords, UserPhoto } from "@/lib/types";

type Album = { photos: UserPhoto[]; maximum: number };
const ALBUM_HEADING = "album";
const ADD_BUTTON = "add";
type Errors = Partial<Record<keyof PhotoWords | "image", string>>;

const EMPTY_WORDS: PhotoWords = { title: "", taken: "", story: "" };
const wordsOf = (p: UserPhoto): PhotoWords => ({
  title: p.title,
  taken: p.taken ?? "",
  story: p.story ?? "",
});

function fieldErrors(err: unknown): Errors | null {
  return (
    ((err as ApiError)?.detail as { errors?: Errors } | undefined)?.errors ??
    null
  );
}

/**
 * Photo album: your photos and the stories behind them. Add a photo with a
 * title and, if you like, when it was taken and its story; open any photo
 * to see it large, change its words, or delete it. Only you can see them.
 */
export default function PhotoAlbumPage() {
  const qc = useQueryClient();
  const album = useQuery(pageQueries.photos);
  const heading = useRef<HTMLHeadingElement>(null);
  const fileInput = useRef<HTMLInputElement>(null);
  const [announcement, setAnnouncement] = useState("");
  const [notice, setNotice] = useState<string | null>(null);
  // A photo chosen to add: redrawn, with a preview, waiting for its words.
  const [adding, setAdding] = useState<{
    blob: Blob;
    url: string;
    width: number;
    height: number;
  } | null>(null);
  const [preparing, setPreparing] = useState(false);
  const [openId, setOpenId] = useState<string | null>(null);
  // Where focus goes when the album shows again: the photo just closed or
  // added ("Back to the album"), the album's heading after a delete, or Add
  // a photo after cancelling. Without it focus fell to the top of the page.
  const [returnTo, setReturnTo] = useState<string | null>(null);

  useEffect(() => heading.current?.focus(), []);
  // The preview's object URL is let go once it is no longer shown.
  useEffect(
    () => () => {
      if (adding) URL.revokeObjectURL(adding.url);
    },
    [adding],
  );

  useEffect(() => {
    if (!returnTo || adding || openId) return;
    if (returnTo === ALBUM_HEADING) {
      focusSoon(
        document.getElementById("photo-album-title"),
        document.getElementById("photo-empty-title"),
      );
    } else if (returnTo === ADD_BUTTON) {
      focusSoon(fileInput.current);
    } else {
      focusSoon(
        document.querySelector<HTMLElement>(`[data-photo-id="${returnTo}"]`),
        document.getElementById("photo-album-title"),
      );
    }
    setReturnTo(null);
  }, [returnTo, adding, openId]);

  const photos = album.data?.photos ?? [];
  const open = photos.find((p) => p.id === openId) ?? null;
  const full = album.data ? photos.length >= album.data.maximum : false;
  // An empty album: one card says what it is for, with Add a photo in it.
  const empty = album.data !== undefined && photos.length === 0 && !adding;

  const update = (fn: (photos: UserPhoto[]) => UserPhoto[]) =>
    qc.setQueryData<Album>(
      keys.photos,
      (d) => d && { ...d, photos: fn(d.photos) },
    );

  const choose = async (file: File | undefined) => {
    if (fileInput.current) fileInput.current.value = "";
    if (!file) return;
    setNotice(null);
    if (!file.type.startsWith("image/")) {
      setNotice("That file is not a photo. Please choose a picture.");
      return;
    }
    setPreparing(true);
    try {
      const { blob, width, height } = await prepareImageWithSize(file);
      setOpenId(null);
      setAdding({ blob, url: URL.createObjectURL(blob), width, height });
    } catch {
      setNotice("We could not read that photo. Please try another one.");
    } finally {
      setPreparing(false);
    }
  };

  const addButton = (
    <label
      className={`btn btn-primary btn-with-icon photo-add${preparing || full ? " is-disabled" : ""}`}
    >
      <MenuIcon name="plus" />
      {preparing ? "Getting the photo ready…" : "Add a photo"}
      <input
        ref={fileInput}
        type="file"
        accept="image/*"
        className="sr-only"
        disabled={preparing || full}
        onChange={(e) => choose(e.target.files?.[0])}
      />
    </label>
  );

  return (
    <>
      <header className="panel-header">
        <h2 ref={heading} tabIndex={-1}>
          Photo album
        </h2>
      </header>
      <LiveAnnouncer message={announcement} />

      <div className="messages photo-page">
        {full && !adding && (
          <p className="hint">
            The album is full ({album.data?.maximum} photos). Delete one to add
            another.
          </p>
        )}
        {notice && (
          <p className="notice error" role="alert">
            {notice}
          </p>
        )}

        {adding && (
          <AddPhoto
            preview={adding}
            onCancel={() => {
              setReturnTo(ADD_BUTTON);
              setAdding(null);
            }}
            onSaved={(photo) => {
              update((list) => [photo, ...list]);
              setReturnTo(photo.id);
              setAdding(null);
              setAnnouncement(`Added “${photo.title}” to your album.`);
            }}
          />
        )}

        {!adding && open && (
          <PhotoDetail
            photo={open}
            onBack={() => {
              setReturnTo(open.id);
              setOpenId(null);
            }}
            onChanged={(photo) => {
              update((list) =>
                list.map((p) => (p.id === photo.id ? photo : p)),
              );
              setAnnouncement("Saved your changes.");
            }}
            onDeleted={(id) => {
              update((list) => list.filter((p) => p.id !== id));
              setReturnTo(ALBUM_HEADING);
              setOpenId(null);
              setAnnouncement("Deleted the photo.");
            }}
          />
        )}

        {album.isPending && (
          <LoadingLine className="empty">Loading your photos…</LoadingLine>
        )}
        {album.isError && (
          <div className="empty" role="alert">
            <p>
              We could not load your photos. <ReportProblem area="memories" />
            </p>
            <button className="btn btn-primary" onClick={() => album.refetch()}>
              Try again
            </button>
          </div>
        )}
        {/* An empty album: what it is for, and the one thing to do, together
            in one card (it was a grey line in the middle of an empty page,
            with Add a photo far off in the corner). */}
        {empty && (
          <section
            className="memory-group memory-group-summaries photo-empty"
            aria-labelledby="photo-empty-title"
          >
            <div className="memory-group-title">
              <span className="memory-group-icon" aria-hidden="true">
                <MenuIcon name="photo" />
              </span>
              <div>
                <h3 id="photo-empty-title">Start your album</h3>
                <p className="memory-group-sub">
                  Your photos and the stories behind them. Only you can see
                  them.
                </p>
              </div>
            </div>
            <div className="photo-empty-body">
              <p>
                Add a photo and the story behind it. Then you can talk about it
                with me, and what you tell me can be added to its story.
              </p>
              {addButton}
            </div>
          </section>
        )}

        {/* The photos in a "Your photos" box, with Add a photo under its
            heading: the same box as the empty album and as Memories, so the
            page looks the same with photos or without. */}
        {album.data && photos.length > 0 && !adding && !open && (
          <section
            className="memory-group memory-group-summaries photo-album-box"
            aria-labelledby="photo-album-title"
          >
            <div className="section-head">
              <div className="memory-group-title">
                <span className="memory-group-icon" aria-hidden="true">
                  <MenuIcon name="photo" />
                </span>
                <div>
                  <h3 id="photo-album-title">Your photos</h3>
                  <p className="memory-group-sub">
                    The stories behind them. Only you can see them.
                  </p>
                </div>
              </div>
              {addButton}
            </div>
            <PhotoTiles photos={photos} onOpen={setOpenId} />
          </section>
        )}
      </div>
    </>
  );
}

// Measured before the browser paints, so the tiles never show in the
// wrong place first; on the server (nothing to measure) a plain effect.
const useBeforePaint =
  typeof window === "undefined" ? useEffect : useLayoutEffect;

/**
 * The album's photos as tiles, each at its own shape (see lib/albumTiles).
 * The list keeps the album's order, newest first, for the keyboard and
 * screen readers; only where each tile is drawn changes. Until the tiles are
 * measured (or where they cannot be) they show as a plain grid.
 */
function PhotoTiles({
  photos,
  onOpen,
}: {
  photos: UserPhoto[];
  onOpen: (id: string) => void;
}) {
  const list = useRef<HTMLUListElement>(null);
  const [layout, setLayout] = useState<{
    width: number;
    places: TilePlace[];
    height: number;
  } | null>(null);

  useBeforePaint(() => {
    const ul = list.current;
    if (!ul || typeof ResizeObserver === "undefined") return;
    let last = "";
    const measure = () => {
      const width = ul.clientWidth;
      if (!width) return;
      const em = parseFloat(getComputedStyle(ul).fontSize) || 20;
      const columns = albumColumns(width, em);
      const tile = (width - (columns - 1) * TILE_GAP) / columns;
      // The tiles take their column's width first; then their heights are
      // read at that width.
      ul.style.setProperty("--tile-width", `${tile}px`);
      ul.classList.add("is-tiles");
      const items = Array.from(ul.children) as HTMLElement[];
      const { places, height } = placeTiles(
        items.map((li) => li.offsetHeight),
        columns,
      );
      const next = {
        width: tile,
        places: places.map((p) => ({
          column: p.column * (tile + TILE_GAP),
          top: p.top,
        })),
        height,
      };
      const key = JSON.stringify(next);
      if (key !== last) {
        last = key;
        setLayout(next);
      }
    };
    measure();
    // Again when the album gets wider or narrower, or a tile's words wrap
    // differently (larger text, a changed title, fonts arriving).
    const sizes = new ResizeObserver(() => measure());
    sizes.observe(ul);
    for (const li of Array.from(ul.children)) sizes.observe(li);
    return () => sizes.disconnect();
  }, [photos]);

  return (
    <ul
      ref={list}
      className={`photo-grid${layout ? " is-tiles" : ""}`}
      aria-labelledby="photo-album-title"
      style={
        layout
          ? ({
              "--tile-width": `${layout.width}px`,
              height: layout.height,
            } as React.CSSProperties)
          : undefined
      }
    >
      {photos.map((photo, i) => {
        const place = layout?.places[i];
        return (
          <li
            key={photo.id}
            style={
              place
                ? { transform: `translate(${place.column}px, ${place.top}px)` }
                : undefined
            }
          >
            <button
              type="button"
              className="photo-card"
              data-photo-id={photo.id}
              onClick={() => onOpen(photo.id)}
            >
              <span
                className="photo-frame"
                style={{ aspectRatio: tileRatio(photo.width, photo.height) }}
              >
                {/* eslint-disable-next-line @next/next/no-img-element */}
                <img src={api.photoImageUrl(photo.id)} alt="" loading="lazy" />
              </span>
              <span className="photo-card-title">{photo.title}</span>
              {photo.taken && (
                <span className="photo-card-taken">{photo.taken}</span>
              )}
            </button>
          </li>
        );
      })}
    </ul>
  );
}

/** Title, when and story: the same boxes for a new photo and for changing one. */
function WordsFields({
  words,
  errors,
  onChange,
  titleRef,
}: {
  words: PhotoWords;
  errors: Errors;
  onChange: (w: PhotoWords) => void;
  titleRef?: React.Ref<HTMLInputElement>;
}) {
  const field = (key: keyof PhotoWords) => ({
    id: `photo-${key}`,
    value: words[key],
    "aria-invalid": Boolean(errors[key]),
    "aria-describedby": errors[key] ? `photo-${key}-error` : undefined,
    onChange: (e: React.ChangeEvent<HTMLInputElement | HTMLTextAreaElement>) =>
      onChange({ ...words, [key]: e.target.value }),
  });
  const error = (key: keyof PhotoWords) =>
    errors[key] && (
      <p id={`photo-${key}-error`} className="field-error">
        {errors[key]}
      </p>
    );
  return (
    <>
      <div className="photo-field">
        <label htmlFor="photo-title" className="question">
          What is this photo?
        </label>
        <input
          ref={titleRef}
          className="text-input"
          maxLength={80}
          placeholder="Our garden in June"
          {...field("title")}
        />
        {error("title")}
      </div>
      <div className="photo-field">
        <label htmlFor="photo-taken" className="question">
          When was it taken? <span className="optional">(optional)</span>
        </label>
        <input
          className="text-input"
          maxLength={60}
          placeholder="Summer 1975"
          {...field("taken")}
        />
        {error("taken")}
      </div>
      <div className="photo-field">
        <label htmlFor="photo-story" className="question">
          The story behind it <span className="optional">(optional)</span>
        </label>
        <textarea
          className="text-input"
          rows={4}
          maxLength={2000}
          {...field("story")}
        />
        {error("story")}
      </div>
    </>
  );
}

function AddPhoto({
  preview,
  onCancel,
  onSaved,
}: {
  preview: { blob: Blob; url: string; width: number; height: number };
  onCancel: () => void;
  onSaved: (photo: UserPhoto) => void;
}) {
  const [words, setWords] = useState<PhotoWords>(EMPTY_WORDS);
  const [errors, setErrors] = useState<Errors>({});
  const [formError, setFormError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  const title = useRef<HTMLInputElement>(null);
  useEffect(() => title.current?.focus(), []);

  const save = async (e: React.FormEvent) => {
    e.preventDefault();
    setFormError(null);
    if (!words.title.trim()) {
      setErrors({ title: "Please give the photo a title." });
      title.current?.focus();
      return;
    }
    setSaving(true);
    try {
      onSaved(await api.addPhoto(preview.blob, words, preview));
    } catch (err) {
      const found = fieldErrors(err);
      if (found) setErrors(found);
      setFormError(
        found?.image ??
          (found
            ? null
            : (err as ApiError)?.message ||
              "We could not add the photo. Please try again."),
      );
      setSaving(false);
    }
  };

  return (
    <form
      className="memory-group photo-card-form"
      onSubmit={save}
      noValidate
      aria-labelledby="photo-add-title"
    >
      <h3 id="photo-add-title">Add a photo</h3>
      <div className="photo-form-body">
        {/* eslint-disable-next-line @next/next/no-img-element */}
        <img
          className="photo-preview"
          src={preview.url}
          alt="The photo you chose"
        />
        <div className="photo-form-fields">
          <WordsFields
            words={words}
            errors={errors}
            onChange={setWords}
            titleRef={title}
          />
        </div>
      </div>
      {formError && (
        <p className="notice error" role="alert">
          {formError}
        </p>
      )}
      <div className="photo-actions">
        <button type="submit" className="btn btn-primary" disabled={saving}>
          {saving ? "Saving…" : "Save photo"}
        </button>
        <button
          type="button"
          className="btn"
          disabled={saving}
          onClick={onCancel}
        >
          Cancel
        </button>
      </div>
    </form>
  );
}

function PhotoDetail({
  photo,
  onBack,
  onChanged,
  onDeleted,
}: {
  photo: UserPhoto;
  onBack: () => void;
  onChanged: (p: UserPhoto) => void;
  onDeleted: (id: string) => void;
}) {
  const [editing, setEditing] = useState(false);
  const [confirming, setConfirming] = useState(false);
  const [words, setWords] = useState<PhotoWords>(() => wordsOf(photo));
  const [errors, setErrors] = useState<Errors>({});
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const title = useRef<HTMLHeadingElement>(null);
  useEffect(() => {
    if (!editing) title.current?.focus();
  }, [editing]);

  const save = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    if (!words.title.trim()) {
      setErrors({ title: "Please give the photo a title." });
      return;
    }
    setBusy(true);
    try {
      onChanged(await api.updatePhoto(photo.id, words));
      setEditing(false);
      setErrors({});
    } catch (err) {
      const found = fieldErrors(err);
      if (found) setErrors(found);
      else setError("We could not save your changes. Please try again.");
    } finally {
      setBusy(false);
    }
  };

  const remove = async () => {
    setBusy(true);
    setError(null);
    try {
      await api.deletePhoto(photo.id);
      onDeleted(photo.id);
    } catch {
      setError("We could not delete the photo. Please try again.");
      setBusy(false);
    }
  };

  return (
    <section
      className="memory-group photo-detail"
      aria-labelledby="photo-detail-title"
    >
      <button
        type="button"
        className="btn btn-with-icon photo-back"
        onClick={onBack}
      >
        <MenuIcon name="back" />
        Back to the album
      </button>
      {/* eslint-disable-next-line @next/next/no-img-element */}
      <img
        className="photo-large"
        src={api.photoImageUrl(photo.id)}
        alt={photo.title}
      />

      {editing ? (
        <form className="photo-form-fields" onSubmit={save} noValidate>
          <WordsFields words={words} errors={errors} onChange={setWords} />
          {error && (
            <p className="notice error" role="alert">
              {error}
            </p>
          )}
          <div className="photo-actions">
            <button type="submit" className="btn btn-primary" disabled={busy}>
              {busy ? "Saving…" : "Save changes"}
            </button>
            <button
              type="button"
              className="btn"
              disabled={busy}
              onClick={() => {
                setWords(wordsOf(photo));
                setErrors({});
                setEditing(false);
              }}
            >
              Cancel
            </button>
          </div>
        </form>
      ) : (
        <>
          <div>
            <h3 id="photo-detail-title" ref={title} tabIndex={-1}>
              {photo.title}
            </h3>
            {photo.taken && <p className="photo-detail-taken">{photo.taken}</p>}
          </div>
          {photo.story ? (
            <p className="photo-story">{photo.story}</p>
          ) : (
            <p className="hint">
              No story yet. Choose Change to add what you remember about it.
            </p>
          )}
          {error && (
            <p className="notice error" role="alert">
              {error}
            </p>
          )}
          {confirming ? (
            <div
              className="photo-confirm"
              role="group"
              aria-labelledby="photo-confirm-text"
            >
              <p id="photo-confirm-text">
                Delete this photo and its story? This can’t be undone.
              </p>
              <div className="photo-actions">
                <button
                  type="button"
                  className="btn btn-danger"
                  disabled={busy}
                  onClick={remove}
                >
                  {busy ? "Deleting…" : "Delete photo"}
                </button>
                <button
                  type="button"
                  className="btn"
                  disabled={busy}
                  onClick={() => setConfirming(false)}
                >
                  Keep it
                </button>
              </div>
            </div>
          ) : (
            <div className="photo-actions">
              {/* A conversation about it, with its title, date and story as
                  background (never the picture): what the album is for. */}
              <Link
                className="btn btn-primary btn-with-icon"
                href={`/chat/new?photo=${encodeURIComponent(photo.id)}`}
              >
                <MenuIcon name="assistant" />
                Talk about this photo
              </Link>
              <button
                type="button"
                className="btn btn-with-icon"
                onClick={() => setEditing(true)}
              >
                <MenuIcon name="pencil" />
                Change
              </button>
              <button
                type="button"
                className="btn btn-with-icon"
                onClick={() => setConfirming(true)}
              >
                <MenuIcon name="close" />
                Delete
              </button>
            </div>
          )}
        </>
      )}
    </section>
  );
}
