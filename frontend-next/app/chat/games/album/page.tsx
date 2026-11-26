"use client";

import Link from "next/link";
import { MenuIcon } from "@/components/MenuIcons";
import { AlbumView } from "@/components/StickerAlbums";

/**
 * The sticker album: this season's stickers and the bookcase of albums by
 * year (components/StickerAlbums.tsx). Its own page, reached from the Games
 * page's album card and from "See your album" on a game's end screen.
 */
export default function AlbumPage() {
  return (
    <>
      <header className="panel-header">
        {/* Back to Games on every screen: the album is part of Games, and the
            usual Back (to the conversation list) shows on phones only. */}
        <Link className="btn back-link album-back" href="/chat/games" aria-label="Back to games">
          <MenuIcon name="back" />
          Games
        </Link>
        <h2>Your sticker album</h2>
      </header>
      {/* "game": the same centred column as the Games page. */}
      <div className="messages game album-page">
        <AlbumView />
      </div>
    </>
  );
}
