import { useRef, type MouseEvent, type RefObject } from "react";
import type { Channel, Workspace } from "./api";
import { ChannelBrowser } from "./ChannelBrowser";
import { CreateChannel } from "./CreateChannel";
import { DirectoryTabs } from "./People";
import type { useChannelManagement } from "./useChannelManagement";

/** Directories › Channels: search, browse and create channels. */
export function ChannelDirectory({
  workspace,
  management,
  navigationGeneration,
  search,
  onSearch,
  onOpen,
  onCreated,
}: {
  workspace: Workspace;
  management: ReturnType<typeof useChannelManagement>;
  /** Opening or closing the form counts as a navigation. */
  navigationGeneration: RefObject<number>;
  search: string;
  onSearch(search: string): void;
  onOpen(event: MouseEvent<HTMLAnchorElement>, channel: Channel): void;
  onCreated(channel: string): void;
}) {
  const createChannelButton = useRef<HTMLButtonElement>(null);
  return (
    <div className="people-view">
      <header>
        <h1>Directories</h1>
        <DirectoryTabs />
      </header>
      <div className="people-search">
        <label>
          Search channels
          <input
            type="search"
            value={search}
            onChange={(e) => onSearch(e.target.value)}
          />
        </label>
        <button
          ref={createChannelButton}
          onClick={() => {
            navigationGeneration.current++;
            management.createForm.show();
          }}
        >
          Create Channel
        </button>
      </div>
      {management.createForm.open ? (
        <CreateChannel
          team={workspace.team}
          taken={workspace.channels
            .filter((c) => !c.is_im && !c.is_mpim)
            .map((c) => c.name)}
          name={management.createForm.name}
          onName={management.createForm.setName}
          isPrivate={management.createForm.isPrivate}
          onPrivacy={management.createForm.setPrivate}
          pending={management.pending}
          unknown={management.unknown}
          error={management.error}
          onClose={() => {
            navigationGeneration.current++;
            management.createForm.close();
            createChannelButton.current?.focus();
          }}
          onCreate={() =>
            void management
              .manage("create", {
                name: management.createForm.name,
                is_private: management.createForm.isPrivate,
              })
              .then((ok) => {
                const id = new URLSearchParams(window.location.search).get(
                  "channel",
                );
                if (ok && id) onCreated(id);
              })
          }
        />
      ) : null}
      <ChannelBrowser
        channels={workspace.channels}
        search={search}
        onOpen={onOpen}
        onManage={management.manage}
      />
    </div>
  );
}
