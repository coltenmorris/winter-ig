# Media kit and Analytics

The two pages at [winterscopex.com/winter-ig](https://winterscopex.com/winter-ig/):

- **Media kit** (`site/index.html`), for brands: followers, reel performance, audience, top reels,
  brand results, and how to work together.
- **Analytics** (`site/analytics.html`): totals by period, when to post, hashtags, a posting calendar,
  every post and reel, stories, and sponsored posts.

Both pages are public, and so are this repository and the numbers saved in it. Don't put anything private here.

## How the numbers update

Three jobs do it (see the **Actions** tab). Instagram syncs are free.

| Job | What it does |
|---|---|
| **Daily Instagram sync** | Reads every number, saves it in `ig_analytics.db` and rebuilds the pages in `docs/`. It also keeps a copy of new and changed covers, because Instagram's picture links end after about five days. It goes ahead when the last full sync is 7 or more hours old. |
| **Hourly story sync** | Saves the counts and a small copy of the picture of stories while they are up, because Instagram drops story counts after 24 hours. Also counts reels that are 24 hours or 7 days old right then. |
| **Clock** | Starts the other two on time, because GitHub's own schedule skips most runs. It needs the one-time setup below. Without it the numbers still update, but often hours late. |

To update right away: **Actions > Daily Instagram sync > Run workflow**.

### Set up the clock (once, about a minute)

1. **Settings > Environments > New environment**. Name it `timer` and press **Configure environment**.
2. Tick **Wait timer**, enter `15`, and press **Save protection rules**.
3. **Actions > Clock > Run workflow**.

The Clock then shows a run that is "Waiting" most of the time. That is normal, and waiting is free. To stop it:
**Actions > Clock**, the **...** menu, **Disable workflow**.

## What the numbers mean

- **Gone from Instagram:** a post that was deleted or archived leaves the pages at the next full sync. Its
  numbers stay in the database, and it returns if the post does.
- **First 24 hours, first week:** taken from counts around those moments. ≈ means there was none within an hour
  (or 7 hours, for the week), so the value is worked out from the counts just before and after.
- **Last 30 and 90 days:** full days in Pacific time, up to and including yesterday.
- **Averages** on the media kit, and the same ones at the top of Analytics, leave out ads, trial reels, and reels
  less than 3 days old, which are still collecting views. With fewer than 3 reels in a range, the next longer range
  is used and the label says so.
- **Brand results** on the media kit: the three sponsored reels with the most views. It updates by itself.
- **Trial reels:** Instagram doesn't say which reels are trial reels. It does say which ones never went to the feed,
  so those count as trial reels. That answer can stay the same after a trial reel is shared with everyone. If so,
  add the reel's link to `on_profile` in `flags.json`, and it counts from the next update.
- Instagram can keep adjusting its counts for up to 48 hours.

## What you can edit

| File | What it holds |
|---|---|
| `partners.json` | The media kit's brand names and "Work with me". |
| `flags.json` | Reels tagged as ads by hand, and links of the trial reels that were shared with everyone (`on_profile`). |
| `deal_ads.json` | Reels confirmed as ads on the deal pages. Copied from there by itself; these win over `flags.json`. |

## Settings

In **Settings > Secrets and variables > Actions**:

| Name | Kind | What it is |
|---|---|---|
| `IG_ACCESS_TOKEN` | secret | The Instagram access token. It only needs to read the account and its insights. |
| `GH_PAT` | secret, optional | A fine-grained GitHub token for this repository only, with **Secrets: read and write**. Lets the sync save a renewed Instagram token. Not needed for a token that never ends. |
| `CONTACT_EMAIL` | variable | Shows the "Contact for partnerships" button. |
| `CREATOR_TAGLINE` | variable, optional | Replaces the Instagram bio on the media kit. |
| `ACCOUNT_CREATED` | variable, optional | The day the account was made, like `June 15th, 2026`. |

### The Instagram token

Newer Meta apps make it under **Unified login**, where it can be set to never end:

1. [developers.facebook.com/apps](https://developers.facebook.com/apps) > the app > **Use cases** > **Customize** >
   **API setup with Unified login** > **Create new configuration**.
2. Access token: **System-user access token**. Expiration: **Never**. Asset: the Instagram account. Permissions: only
   `instagram_basic` and `instagram_manage_insights`. Meta leaves the second one out unless you add it, and without it
   there are no views.
3. Under **Generate access tokens**, press **Generate token** next to the account. The token starts with `EAA` and is
   shown only once. Save it as `IG_ACCESS_TOKEN`.

A token made with **Instagram Login** (it starts with `IG`) lasts 60 days and is renewed every week, as long as `GH_PAT`
is set. Any other token has to be replaced by hand before it ends, or the numbers stop.

## On your own computer

```
pip install -r requirements.txt pytest
cp .env.example .env            # paste the token after IG_ACCESS_TOKEN=
python sync.py                  # reads the numbers
python build_site.py            # builds the pages in docs/
python -m http.server -d docs   # shows them at http://localhost:8000
python -m pytest tests
```

`app.py` and the files it uses (`media_kit.py`, `kit.py`, `creator.py`, `calendar_page.py`, `live.py`, `shared.py`,
`.streamlit/`) show these pages in Streamlit, with a live follower count. The website doesn't use them. Their media kit
says the same as the website's: after changing `site/index.html`, make the same change in `kit.py`
(`tests/test_streamlit_kit.py` fails until both agree). Their Analytics and Calendar pages are an older version.
