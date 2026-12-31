import React from 'react'
import { Route, BrowserRouter as Router, Routes } from 'react-router-dom'
import { createTheme, ThemeProvider } from '@mui/material/styles'
import { CssBaseline } from '@mui/material'
import Login from './views/Login'
import Watch from './views/Watch'
import ViewImage from './views/ViewImage'
import Dashboard from './views/Dashboard'
import Home from './views/Home'
import NotFound from './views/NotFound'
import LinkEnded from './views/LinkEnded'
import Settings from './views/Settings'
import ImageFeed from './views/ImageFeed'
import Games from './views/Games'
import GameVideos from './views/GameVideos'
import Folders from './views/Folders'
import FolderView from './views/FolderView'
import Tags from './views/Tags'
import TagVideos from './views/TagVideos'
import Collections from './views/Collections'
import CollectionView from './views/CollectionView'
import FileManager from './views/FileManager'
import HearthShares from './views/HearthShares'
import Trash from './views/Trash'
import Profile from './views/Profile'
import SetupPassword from './views/SetupPassword'
import RequestAccount from './views/RequestAccount'
import HearthPage from './views/HearthPage'
import Account from './views/Account'
import Editor from './views/Editor'
import darkTheme from './common/darkTheme'
import { getSetting } from './common/utils'
import { loadUiConfig } from './common/uiConfig'
import AuthWrapper from './components/utils/AuthWrapper'
import LandingRoute from './components/utils/LandingRoute'
import MainNavbar from './components/nav/MainNavbar'
import GlobalDragDropOverlay from './components/utils/GlobalDragDropOverlay'
import QuickShareRoute from './components/quick/QuickShareRoute'
import QuickShareEmbed from './views/QuickShareEmbed'
import QuickShareView from './views/QuickShareView'
import RendersTray from './components/renders/RendersTray'
import TrashHost from './components/trash/TrashHost'

const muitheme = createTheme(darkTheme)

// Loaded on their own so hls.js and the chat stay out of the main bundle.
const LiveStream = React.lazy(() => import('./views/LiveStream'))
const LiveVod = React.lazy(() => import('./views/LiveVod'))
const LiveChat = React.lazy(() => import('./views/LiveChat'))
const LiveHome = React.lazy(() => import('./views/LiveHome'))
const Embed = React.lazy(() => import('./views/Embed'))
// MainNavbar hands its child the signed-in user's props; pass them through Suspense.
const LazyLiveStream = (props) => (
  <React.Suspense fallback={null}>
    <LiveStream {...props} />
  </React.Suspense>
)
const LazyLiveHome = (props) => (
  <React.Suspense fallback={null}>
    <LiveHome {...props} />
  </React.Suspense>
)
const LazyLiveVod = (props) => (
  <React.Suspense fallback={null}>
    <LiveVod {...props} />
  </React.Suspense>
)

export default function App() {
  React.useEffect(() => {
    loadUiConfig().catch((err) => console.error(err))
  }, [])

  // The player other sites put in their pages is on its own: no sidebar, no trays, no
  // questions about who is signed in.
  const embed = window.location.pathname.match(/^\/embed\/([^/]+)\/?$/)
  if (embed)
    return (
      <ThemeProvider theme={muitheme}>
        <CssBaseline />
        <React.Suspense fallback={null}>
          <Embed videoId={embed[1]} />
        </React.Suspense>
      </ThemeProvider>
    )

  // The same for the upload box.
  if (/^\/quick\/embed\/?$/.test(window.location.pathname))
    return (
      <Router>
        <ThemeProvider theme={muitheme}>
          <CssBaseline />
          <QuickShareEmbed />
          <TrashHost />
        </ThemeProvider>
      </Router>
    )

  const drawerOpen = getSetting('drawerOpen') === undefined ? true : getSetting('drawerOpen')

  return (
    <Router>
      <ThemeProvider theme={muitheme}>
        <CssBaseline />
        <GlobalDragDropOverlay>
          <Routes>
            {/* "/" is not a page of its own: it forwards to whichever page the
                administrator put at the top of the sidebar. The Videos page it
                used to hold now lives at "/videos" so that the sidebar can link
                to it without passing back through that decision. */}
            <Route path="/" element={<LandingRoute />} />
            <Route
              path="/videos"
              element={
                <AuthWrapper browse>
                  <MainNavbar
                    page="/videos"
                    collapsed={!drawerOpen}
                    searchable
                    styleToggle
                    searchPlaceholder="Search title, game, or #tag..."
                  >
                    <Dashboard />
                  </MainNavbar>
                </AuthWrapper>
              }
            />
            <Route
              path="/home"
              element={
                <AuthWrapper browse>
                  <MainNavbar
                    page="/home"
                    collapsed={!drawerOpen}
                    searchable
                    styleToggle
                    searchPlaceholder="Search title, game, or #tag..."
                  >
                    <Home />
                  </MainNavbar>
                </AuthWrapper>
              }
            />
            <Route
              path="/login"
              element={
                <MainNavbar page="/login" mainPadding={0} toolbar={false}>
                  <AuthWrapper>
                    <Login />
                  </AuthWrapper>
                </MainNavbar>
              }
            />
            <Route
              path="/settings"
              element={
                <AuthWrapper collapsed={!drawerOpen} redirect={'/login'}>
                  <MainNavbar page="/settings" mainPadding={0}>
                    <Settings />
                  </MainNavbar>
                </AuthWrapper>
              }
            />
            <Route
              path="/games"
              element={
                <AuthWrapper browse>
                  <MainNavbar page="/games" collapsed={!drawerOpen} searchable searchPlaceholder="Search games...">
                    <Games />
                  </MainNavbar>
                </AuthWrapper>
              }
            />
            <Route
              path="/games/:gameId"
              element={
                <AuthWrapper browse>
                  <MainNavbar
                    page="/games"
                    collapsed={!drawerOpen}
                    styleToggle
                    mainPadding={0}
                    searchable
                    searchPlaceholder="Search title..."
                  >
                    <GameVideos />
                  </MainNavbar>
                </AuthWrapper>
              }
            />
            <Route
              path="/folders"
              element={
                <AuthWrapper browse>
                  <MainNavbar page="/folders" collapsed={!drawerOpen} searchable searchPlaceholder="Search folders...">
                    <Folders />
                  </MainNavbar>
                </AuthWrapper>
              }
            />
            <Route
              path="/folder/:folderUuid"
              element={
                <AuthWrapper>
                  <MainNavbar
                    page="/folders"
                    collapsed={!drawerOpen}
                    styleToggle
                    mainPadding={0}
                    searchable
                    searchPlaceholder="Search title..."
                  >
                    <FolderView />
                  </MainNavbar>
                </AuthWrapper>
              }
            />
            <Route
              path="/tags"
              element={
                <AuthWrapper browse>
                  <MainNavbar page="/tags" collapsed={!drawerOpen} searchable searchPlaceholder="Search tags...">
                    <Tags />
                  </MainNavbar>
                </AuthWrapper>
              }
            />
            <Route
              path="/tags/:tagId"
              element={
                <AuthWrapper browse>
                  <MainNavbar
                    page="/tags"
                    collapsed={!drawerOpen}
                    styleToggle
                    mainPadding={0}
                    searchable
                    searchPlaceholder="Search title..."
                  >
                    <TagVideos />
                  </MainNavbar>
                </AuthWrapper>
              }
            />
            <Route
              path="/collections"
              element={
                <AuthWrapper browse>
                  <MainNavbar
                    page="/collections"
                    collapsed={!drawerOpen}
                    searchable
                    searchPlaceholder="Search collections..."
                  >
                    <Collections />
                  </MainNavbar>
                </AuthWrapper>
              }
            />
            <Route
              path="/collections/:uuid"
              element={
                <AuthWrapper>
                  <MainNavbar page="/collections" collapsed={!drawerOpen} mainPadding={0} hideTopBar>
                    <CollectionView />
                  </MainNavbar>
                </AuthWrapper>
              }
            />
            <Route
              path="/watch/:id"
              element={
                <AuthWrapper>
                  <MainNavbar collapsed={true} page="/watch">
                    <Watch />
                  </MainNavbar>
                </AuthWrapper>
              }
            />
            <Route
              path="/link-ended"
              element={
                <AuthWrapper>
                  <MainNavbar collapsed={true} page="/watch">
                    <LinkEnded expired />
                  </MainNavbar>
                </AuthWrapper>
              }
            />
            <Route
              path="/images"
              element={
                <AuthWrapper browse>
                  <MainNavbar
                    page="/images"
                    collapsed={!drawerOpen}
                    styleToggle
                    searchable
                    searchPlaceholder="Search title, game, or #tag..."
                  >
                    <ImageFeed />
                  </MainNavbar>
                </AuthWrapper>
              }
            />
            <Route
              path="/image/:id"
              element={
                <AuthWrapper>
                  <MainNavbar collapsed={true} page="/image">
                    <ViewImage />
                  </MainNavbar>
                </AuthWrapper>
              }
            />
            <Route
              path="/files"
              element={
                <AuthWrapper redirect={'/login'}>
                  <MainNavbar page="/files" collapsed={!drawerOpen}>
                    <FileManager />
                  </MainNavbar>
                </AuthWrapper>
              }
            />
            <Route
              path="/hearth-shares"
              element={
                <AuthWrapper redirect={'/login'}>
                  <MainNavbar page="/hearth-shares" collapsed={!drawerOpen} searchable searchPlaceholder="Search title or person...">
                    <HearthShares />
                  </MainNavbar>
                </AuthWrapper>
              }
            />
            <Route
              path="/trash"
              element={
                <AuthWrapper redirect={'/login'}>
                  <MainNavbar page="/trash" collapsed={!drawerOpen} searchable searchPlaceholder="Search the trash...">
                    <Trash />
                  </MainNavbar>
                </AuthWrapper>
              }
            />
            <Route
              path="/quick"
              element={
                <AuthWrapper>
                  <QuickShareRoute collapsed={!drawerOpen} />
                </AuthWrapper>
              }
            />
            <Route
              path="/quick/all-uploads"
              element={
                <AuthWrapper redirect={'/login'}>
                  <QuickShareRoute all collapsed={!drawerOpen} />
                </AuthWrapper>
              }
            />
            {/* What a quick share's link opens (/q/<code>), whoever opens it. */}
            <Route path="/quick/:code" element={<QuickShareView />} />
            <Route
              path="/profile/:username"
              element={
                <AuthWrapper browse>
                  <MainNavbar page="/profile" collapsed={!drawerOpen} mainPadding={0}>
                    <Profile />
                  </MainNavbar>
                </AuthWrapper>
              }
            />
            {/* Live: who is streaming (/live), each streamer's room (/live/<username>) and
                the saved streams. /live lists rooms, so where browsing needs an account a
                visitor who isn't signed in is sent on. A room and a saved stream are direct
                links, like a video's: who may watch is the server's call (a private room
                needs its link). */}
            <Route
              path="/live"
              element={
                <AuthWrapper browse>
                  <MainNavbar page="/live" collapsed={true} mainPadding={0} hideTopBar>
                    <LazyLiveHome />
                  </MainNavbar>
                </AuthWrapper>
              }
            />
            <Route
              path="/live/:room"
              element={
                <AuthWrapper>
                  <MainNavbar page="/live" collapsed={true} mainPadding={0} hideTopBar>
                    <LazyLiveStream />
                  </MainNavbar>
                </AuthWrapper>
              }
            />
            {/* A room's chat in a window of its own ("Pop out chat"): no sidebar, only the chat. */}
            <Route
              path="/live/:room/chat"
              element={
                <AuthWrapper>
                  <React.Suspense fallback={null}>
                    <LiveChat />
                  </React.Suspense>
                </AuthWrapper>
              }
            />
            <Route
              path="/live/vod/:id"
              element={
                <AuthWrapper>
                  <MainNavbar page="/live" collapsed={true} mainPadding={0} hideTopBar>
                    <LazyLiveVod />
                  </MainNavbar>
                </AuthWrapper>
              }
            />
            <Route
              path="/edit/:id"
              element={
                <AuthWrapper redirect={'/login'}>
                  <Editor />
                </AuthWrapper>
              }
            />
            {/* How to get Hearth, for people who can't use the website (Settings → Access). */}
            <Route
              path="/hearth"
              element={
                <AuthWrapper>
                  <HearthPage />
                </AuthWrapper>
              }
            />
            {/* All there is for someone signed in to a website for administrators only. */}
            <Route
              path="/account"
              element={
                <AuthWrapper redirect={'/login'} own>
                  <Account />
                </AuthWrapper>
              }
            />
            <Route
              path="/request-account"
              element={
                <MainNavbar page="/request-account" mainPadding={0} toolbar={false}>
                  <AuthWrapper>
                    <RequestAccount />
                  </AuthWrapper>
                </MainNavbar>
              }
            />
            <Route
              path="/setup-password"
              element={
                <MainNavbar page="/setup-password" mainPadding={0} toolbar={false}>
                  <SetupPassword />
                </MainNavbar>
              }
            />
            <Route
              path="*"
              element={
                <AuthWrapper>
                  <MainNavbar page="*">
                    <NotFound />
                  </MainNavbar>
                </AuthWrapper>
              }
            />
          </Routes>
        </GlobalDragDropOverlay>
        <RendersTray />
        <TrashHost />
      </ThemeProvider>
    </Router>
  )
}
