"use client";

import { useQuery, useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { useState } from "react";
import { LoadingLine } from "./LoadingLine";
import { MenuIcon } from "./MenuIcons";
import { ReportProblem } from "./ReportProblem";
import { APP_LOCALE } from "@/lib/dates";
import { mediaUrl } from "@/lib/media";
import { pageQueries, prefetchPage } from "@/lib/pageQueries";
import type { GameCollection, GameOption, StickerAlbum } from "@/lib/types";

/** The album's own page. */
export const ALBUM_HREF = "/chat/games/album";

// The sticker albums (backend/games/core/collection.py): one album a season,
// the first game finished each day earning that day's sticker, kept on a
// bookcase by year. Shaped in a preview with the project's owner first.

// Names that keep their capital mid-sentence ("a Christmas cake").
const PROPER = /^(Christmas|Easter|Halloween|Bonfire)\b/;

/** "Potato with an autumn leaf" → "a potato with an autumn leaf". */
export const withArticle = (label: string) => {
  const name = PROPER.test(label) ? label : label.charAt(0).toLowerCase() + label.slice(1);
  return /^[aeiou]/i.test(name) ? `an ${name}` : `a ${name}`;
};

const longDate = (iso: string) =>
  new Date(`${iso}T12:00:00`).toLocaleDateString(APP_LOCALE, { day: "numeric", month: "long", year: "numeric" });

/**
 * On an end screen: "You earned a new autumn sticker: an onion!" with the
 * sticker, or, when no sticker came, the note why (today's is already in the
 * album; the album is full). Never names a game: stickers belong to the season.
 */
export function StickerNews({ sticker, note }: { sticker?: GameOption | null; note?: string | null }) {
  if (sticker) {
    const src = mediaUrl(sticker.image_url);
    const season = (sticker.description ?? "").split("|")[0];
    return (
      <div className="game-new-sticker" role="status">
        {/* eslint-disable-next-line @next/next/no-img-element */}
        {src && <img src={src} alt="" width={64} height={64} />}
        <p>
          <strong>
            You earned a new {season ? `${season} ` : ""}sticker: {withArticle(sticker.label)}!
          </strong>
          <span>It is in your sticker album.</span>
        </p>
        <Link className="btn" href={ALBUM_HREF}>
          See your album
        </Link>
      </div>
    );
  }
  if (note) {
    return (
      <div className="game-sticker-note" role="status">
        <p>{note}</p>
        <Link className="btn btn-quiet" href={ALBUM_HREF}>
          See your album
        </Link>
      </div>
    );
  }
  return null;
}

/**
 * On the Games page, under Today's puzzle: one quiet line, the whole of it
 * the link ("★ Your sticker album · Autumn harvest: 2 of 33 · Open album →").
 * A card with pictures pushed the games down a laptop screen; the album is
 * also one tap from every end screen. Before the first sticker it says how
 * to start one, so a new player knows the album is there.
 */
export function AlbumCard() {
  const queryClient = useQueryClient();
  const collection = useQuery(pageQueries.gameCollection);
  const data = collection.data;
  if (!data) return null;
  const current = data.albums.find((a) => a.id === data.current) ?? data.albums[0];
  const done = !!current && current.stickers.length >= current.total;
  return (
    <Link
      className="album-line"
      href={ALBUM_HREF}
      onMouseEnter={() => prefetchPage(queryClient, ALBUM_HREF)}
      onFocus={() => prefetchPage(queryClient, ALBUM_HREF)}
    >
      <MenuIcon name="star" />
      {data.has_any && current ? (
        <span className="album-line-text">
          <strong>Your sticker album</strong>
          <span className="sticker-count">
            {/* The season's name is left out on a phone, to keep this one line. */}
            <span className="album-line-season">{current.title}: </span>
            {done ? "complete" : `${current.stickers.length} of ${current.total}`}
          </span>
        </span>
      ) : (
        <span className="album-line-text">
          <strong>Start a sticker album</strong>
          <span className="sticker-count">Finish any game to earn your first sticker</span>
        </span>
      )}
      <span className="album-line-open">
        {/* Words hidden on a phone, where the arrow is enough: the line is the link. */}
        <span className="album-line-open-words">Open album</span>
        <MenuIcon name="forward" />
      </span>
    </Link>
  );
}

/**
 * The album page's content: this season's album (or one picked from the
 * shelf), its stickers with a caption when tapped, and the bookcase.
 */
export function AlbumView() {
  const collection = useQuery(pageQueries.gameCollection);
  const data = collection.data;
  const [viewing, setViewing] = useState<string | null>(null);
  const [selected, setSelected] = useState<number | null>(null);
  if (collection.isPending) return <LoadingLine className="empty">Opening your album…</LoadingLine>;
  if (collection.isError || !data) {
    return (
      <div className="empty" role="alert">
        <p>
          Your album could not be opened just now. <ReportProblem area="games" />
        </p>
        <button className="btn btn-primary" onClick={() => collection.refetch()}>
          Try again
        </button>
      </div>
    );
  }
  if (!data.has_any) {
    return (
      <>
        <p className="empty">
          Finish a game to earn your first sticker. One new sticker comes each day you play.{" "}
          <Link href="/chat/games">Choose a game</Link>
        </p>
        <HowStickersWork open />
      </>
    );
  }

  const current = data.albums.find((a) => a.id === data.current) ?? data.albums[0];
  const album = data.albums.find((a) => a.id === viewing) ?? current;
  const isCurrent = album.id === current.id;
  const count = album.stickers.length;
  const done = count >= album.total;
  const chosen = selected !== null ? album.stickers[selected] : null;

  const pick = (id: string) => {
    setViewing(id === current.id ? null : id);
    setSelected(null);
  };

  return (
    <section className="sticker-album" aria-labelledby="album-title">
      <div className="album-head">
        <h3 id="album-title">
          {album.title} {album.year}
          {isCurrent && <span className="album-now"> (this season)</span>}
        </h3>
        <span className="sticker-count">{done ? `All ${album.total} collected!` : `${count} of ${album.total} stickers`}</span>
      </div>
      <p className="sticker-note">
        {album.months} {album.year}.{" "}
        {isCurrent
          ? data.today_earned
            ? "Today’s new sticker is in. Come back tomorrow for another."
            : "Finish any game today to earn a new sticker."
          : "An album from an earlier season, kept to look back on."}
      </p>
      {isCurrent && (
        <div className="album-bar" aria-hidden="true">
          <span style={{ width: `${(count / album.total) * 100}%` }} />
        </div>
      )}
      {/* What the "?" spaces are: stickers still to come, not ones missed. */}
      {isCurrent && !done && (
        <p className="sticker-to-come">
          {album.total - count} sticker{album.total - count === 1 ? "" : "s"} still to come this season
        </p>
      )}
      <ul className="sticker-grid">
        {album.stickers.map((sticker, i) => {
          const src = mediaUrl(sticker.image_url);
          return (
            <li key={sticker.id}>
              <button
                className="sticker-slot"
                aria-pressed={selected === i}
                aria-label={`${sticker.label}, earned ${longDate(sticker.earned_on)}`}
                onClick={() => setSelected(selected === i ? null : i)}
              >
                {/* eslint-disable-next-line @next/next/no-img-element */}
                {src && <img src={src} alt="" />}
              </button>
            </li>
          );
        })}
        {/* Spaces still to fill, in this season's album only: a past album
            shows what was collected, a keepsake, not what was missed. */}
        {isCurrent &&
          Array.from({ length: Math.max(0, album.total - count) }, (_, i) => (
            <li key={`to-come-${i}`} className="is-to-come" aria-hidden="true">
              ?
            </li>
          ))}
      </ul>
      <p className="sticker-caption" aria-live="polite">
        {chosen ? (
          <>
            <strong>{chosen.label}</strong>: earned {longDate(chosen.earned_on)}.
          </>
        ) : (
          <span className="sticker-hint">Tap a sticker to see its name and when you earned it.</span>
        )}
      </p>

      <HowStickersWork />
      <Bookcase data={data} viewing={album.id} onPick={pick} />
    </section>
  );
}

/**
 * The rules in one place, folded away once a player has stickers (open
 * before the first). Matches backend/games/core/collection.py.
 */
function HowStickersWork({ open = false }: { open?: boolean }) {
  return (
    <details className="sticker-howto" open={open}>
      <summary>How stickers work</summary>
      <ul>
        <li>Finish any game, and the first one you finish each day earns a new sticker.</li>
        <li>A game you stop before the end doesn’t count.</li>
        <li>Each season has its own album of 33 stickers. A new one begins every three months.</li>
        <li>Your albums stay on your shelf to look back on.</li>
        <li>There’s no rush: missing a day is fine, and nothing is ever lost.</li>
      </ul>
    </details>
  );
}

/**
 * The bookcase: a plank for each year, newest first, its albums standing on
 * it with their covers out (the album's first sticker, so years differ),
 * this year's later albums as outlined spaces. This year and last are in
 * view; older years fold away. Older albums' paper deepens a little, up to
 * three steps, and gets photo-corner tabs: kept, not worn.
 */
function Bookcase({ data, viewing, onPick }: { data: GameCollection; viewing: string; onPick: (id: string) => void }) {
  const thisYear = Number(data.today.slice(0, 4));
  const years = [...new Set(data.albums.map((a) => a.year))].sort((a, b) => b - a);
  if (!years.includes(thisYear)) years.unshift(thisYear);

  const shelf = (year: number) => {
    const albums = data.albums.filter((a) => a.year === year).sort((a, b) => a.quarter - b.quarter);
    const coming = year === thisYear ? data.coming : [];
    const complete = albums.filter((a) => a.stickers.length >= a.total).length;
    const age = Math.min(3, thisYear - year);
    return {
      note: complete ? `${complete} album${complete === 1 ? "" : "s"} complete` : "",
      books: (
        <>
          <ul className="books">
            {albums.map((a) => (
              <li key={a.id}>
                <AlbumBook album={a} age={age} current={a.id === data.current} pressed={a.id === viewing} onPick={onPick} />
              </li>
            ))}
            {coming.map((c) => (
              <li key={c.id}>
                <span className="book is-coming" aria-label={`${c.title} ${c.year}, coming in ${c.starts}`}>
                  <strong>{c.title}</strong>
                  <span>Coming in {c.starts}</span>
                </span>
              </li>
            ))}
          </ul>
          <div className="plank" aria-hidden="true" />
        </>
      ),
    };
  };

  return (
    <div className="bookcase-wrap">
      <p className="bookcase-label">Your shelf</p>
      <div className="bookcase">
        {years.map((year, i) => {
          const s = shelf(year);
          return i < 2 ? (
            <div key={year}>
              <p className="shelf-year">
                {year}
                {s.note && <span className="sticker-count">{s.note}</span>}
              </p>
              {s.books}
            </div>
          ) : (
            <details key={year} className="shelf-older">
              <summary>
                {year}
                {s.note && <span className="sticker-count"> {s.note}</span>}
              </summary>
              {s.books}
            </details>
          );
        })}
        {data.anniversary && (
          <p className="anniversary">
            {/* eslint-disable-next-line @next/next/no-img-element */}
            <img src={mediaUrl(data.anniversary.image_url) ?? ""} alt="" width={48} height={48} />
            <span>
              <strong>{data.anniversary.label}</strong>
              <span className="sticker-count">A special sticker for a year of playing. Thank you!</span>
            </span>
          </p>
        )}
      </div>
    </div>
  );
}

function AlbumBook({
  album,
  age,
  current,
  pressed,
  onPick,
}: {
  album: StickerAlbum;
  age: number;
  current: boolean;
  pressed: boolean;
  onPick: (id: string) => void;
}) {
  const count = album.stickers.length;
  const done = count >= album.total;
  const state = done ? "complete" : `${count} of ${album.total}`;
  const cover = mediaUrl(album.cover_url);
  return (
    <button
      className={`book is-${album.season}${age ? ` age-${age}` : ""}`}
      aria-pressed={pressed}
      aria-label={`${album.title} ${album.year}, ${state}${current ? ", this season" : ""}`}
      onClick={() => onPick(album.id)}
    >
      <span className="book-cover">
        {/* eslint-disable-next-line @next/next/no-img-element */}
        {cover && <img src={cover} alt="" />}
      </span>
      <span className="book-plate">
        <strong>{album.title}</strong>
        <span className={done ? "book-done" : "sticker-count"}>
          {done ? "✓ complete" : state}
          {current ? " · now" : ""}
        </span>
      </span>
    </button>
  );
}
